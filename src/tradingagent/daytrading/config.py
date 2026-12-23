"""Einstellungen des Daytrading-Bereichs."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

PATH = Path(__file__).resolve().parents[3] / "config" / "daytrading.yaml"


@dataclass(frozen=True)
class Wert:
    id: str
    symbol: str
    name: str
    markt: str
    klasse: str
    quelle: str
    waehrung: str
    sitzung: str
    verzoegerung: int


@dataclass(frozen=True)
class Config:
    konto: dict[str, Any]
    plan: dict[str, Any]
    klassen: dict[str, dict[str, Any]]
    freigabe: dict[str, Any]
    werte: dict[str, Wert]
    modi: dict[str, dict[str, Any]]
    modus: str = "lang"

    def als(self, name: str) -> "Config":
        """Einstellungen einer Betriebsart: eigene Werteliste, sonst dieselben Regeln."""
        m = self.modi[name]
        return replace(self, plan={**self.plan, **{k: v for k, v in m.items() if k not in ("name", "maerkte")}},
                       werte={k: w for k, w in self.werte.items() if w.markt in m["maerkte"]}, modus=name)

    def kosten(self, klasse: str) -> float:
        """Kosten je Ausführung als Anteil vom Kurs."""
        return float(self.klassen[klasse]["kosten"]) / 100


def load(path: Path = PATH) -> Config:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    k = raw["konto"]
    if not 0.1 <= k["risiko_prozent"] <= k["risiko_max_prozent"] <= 1.0:
        raise ValueError("Risiko je Trade muss zwischen 0,1 und 1,0 % liegen")
    werte = {}
    for markt, items in raw["werte"].items():
        m = raw["maerkte"][markt]
        for vid, (sym, name) in items.items():
            werte[vid] = Wert(vid, sym, name, markt, m["klasse"], m["quelle"], m["waehrung"], m["sitzung"], int(m["verzoegerung"]))
    return Config(k, raw["plan"], raw["klassen"], raw["freigabe"], werte, raw["modi"])
