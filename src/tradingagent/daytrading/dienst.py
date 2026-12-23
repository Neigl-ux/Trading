"""Dauerdienst auf dem Server (systemd „ta-daytrading“).

Zwei getrennte Läufe:  python -m tradingagent.daytrading.dienst kurz   (Trades bis 5 Minuten, 1-Minuten-Kerzen)
                       python -m tradingagent.daytrading.dienst lang   (Vergleich bis 6 Stunden, 15-Minuten-Signale)
Krypto-Kerzen kommen laufend über einen WebSocket, alle übrigen Werte im Sammelabruf von Yahoo, sobald eine Kerze fertig ist (nur
offene Märkte). Mit jeder fertigen Kerze werden laufende Trades überwacht und neue Setups gesucht. Ergebnis: daytrading_<Lauf>.json
(Übersicht) und dt/<Lauf>_<Wert>.json (Kerzen für die Analyse), beide verschlüsselt wie alle Daten der App.

Alles ist Spielgeld. Ein Setup erscheint nur dann als Handelssignal, wenn es im Rückblick die Freigabe bestanden hat
(app/daytrading_test.json); sonst läuft es als Probe mit.
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from .. import notify
from ..data.sessions import SESSIONS
from . import config as konfig
from . import quellen
from .analyse import ebenen, kennzahlen, marktlage
from .journal import Journal
from .kalender import Kalender
from .risiko import Offen, Waechter, groesse, korrelationen
from .rueckblick import ROOT, gruppen, kennwerte
from .setups import MARKEN, NAMEN, SETUPS, suchen
from .verlauf import OFFEN, WARTET, ZU, Trade

VERSION = "Basis 1.0"
SITE = Path(os.environ.get("TA_EXPORT_DIR", "/var/lib/trading-agent/site/data")).parent
DATEN = Path(os.environ.get("TA_DT_DIR", "/var/lib/trading-agent/data"))
QUOTES = Path(os.environ.get("TA_QUOTES_FILE", "/var/lib/trading-agent/quotes.json"))
KEIN_TRADE = "Aktuell kein ausreichend hochwertiges Setup vorhanden."


class BinanceStrom(threading.Thread):
    """Kerzen aller Krypto-Werte über einen WebSocket. Bricht er ab, wird neu verbunden; die Lücke füllt der Dienst per Abruf."""

    def __init__(self, symbole: dict[str, str], minuten: int = 5):
        super().__init__(daemon=True)
        self.minuten = minuten
        self.symbole = {s.lower(): v for v, s in symbole.items()}
        self.kurs: dict[str, tuple[float, float]] = {}      # Wert -> (Kurs, Zeit)
        self.fertig: list[tuple[str, pd.DataFrame]] = []
        self.schloss = threading.Lock()
        self.verbindungen = 0

    def verarbeiten(self, text: str) -> None:
        k = json.loads(text)["data"]["k"]
        vid = self.symbole.get(k["s"].lower())
        if not vid:
            return
        with self.schloss:
            self.kurs[vid] = (float(k["c"]), time.time())
            if k["x"]:
                self.fertig.append((vid, pd.DataFrame({"open": [float(k["o"])], "high": [float(k["h"])], "low": [float(k["l"])], "close": [float(k["c"])],
                                                       "volume": [float(k["v"])], "buy": [float(k["V"])]}, index=pd.DatetimeIndex([pd.Timestamp(k["t"], unit="ms", tz="UTC")], name="ts"))))

    def abholen(self) -> list[tuple[str, pd.DataFrame]]:
        with self.schloss:
            x, self.fertig = self.fertig, []
        return x

    def run(self) -> None:
        from websockets.sync.client import connect

        url = "wss://stream.binance.com:443/stream?streams=" + "/".join(f"{s}@kline_{self.minuten}m" for s in self.symbole)
        warte = 2
        while True:
            try:
                with connect(url, open_timeout=15) as ws:
                    self.verbindungen += 1
                    warte = 2
                    while True:
                        self.verarbeiten(ws.recv(timeout=60))
            except Exception as err:  # noqa: BLE001 – neu verbinden
                print(f"Binance-Strom: {type(err).__name__} {err}; neuer Versuch in {warte} s", flush=True)
                time.sleep(warte)
                warte = min(60, warte * 2)


def fertige_kerzen(d: pd.DataFrame, jetzt: pd.Timestamp, verzoegerung: int, schritt: pd.Timedelta) -> pd.DataFrame:
    return d[d.index + schritt <= jetzt - pd.Timedelta(minutes=verzoegerung)]


def rund(x, n: int = 6):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return None
    return float(f"{float(x):.{n}g}") if isinstance(x, (float, np.floating)) else x


class Dienst:
    def __init__(self, cfg: konfig.Config | None = None, journal: Journal | None = None, box=None, site: Path = SITE, strom=None, kalender: Kalender | None = None,
                 test_datei: Path = ROOT / "app" / "daytrading_test.json", senden=notify.send):
        self.cfg = cfg or konfig.load()
        self.modus = self.cfg.modus
        self.schritt = pd.Timedelta(minutes=self.cfg.plan["verlauf_minuten"])
        self.takt = f"{self.cfg.plan['verlauf_minuten']}m"
        self.kurz = self.cfg.plan["verlauf_minuten"] == 1
        self.tage = 8 if self.kurz else 60                    # so viel Verlauf bleibt im Speicher
        self.frist = 2 if self.kurz else 12                   # so viele Minuten darf die letzte Kerze zusätzlich zur Verzögerung alt sein
        self.j = journal or Journal(DATEN / f"daytrading_{self.modus}.sqlite")
        self.box, self.site, self.strom, self.senden = box, site, strom, senden
        self.kalender = kalender or Kalender(DATEN / f"daytrading_kalender_{self.modus}.json")
        self.kurse: dict[str, pd.DataFrame] = {}
        self.f: dict[str, pd.DataFrame] = {}
        self.eur = {"EUR": 1.0, "USD": self.j.lies("eurusd_faktor", 0.0)}
        self.fehler: dict[str, str] = {}
        self.letzter_abruf = 0
        self.verbindungen = 0
        w = self.j.lies("waechter") or {}
        self.w = Waechter(self.cfg.konto, w.get("kapital", float(self.cfg.konto["kapital_eur"])), w.get("tag", ""), w.get("tages_ergebnis", 0.0), w.get("serie", 0))
        self.lauf = {nr: (t, m) for nr, t, m in self.j.offene()}
        for t, m in self.lauf.values():
            self.w.offen.append(self._offen(t, m["groesse"]))
        try:
            self.test = json.loads(test_datei.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.test = {}
        self.frei = {(x["klasse"], x["setup"]) for x in self.test.get(self.modus, {}).get("freigabe", []) if x["freigegeben"]}

    def _offen(self, t: Trade, g: dict) -> Offen:
        return Offen(t.plan.id, t.plan.seite, self.cfg.werte[t.plan.id].klasse, g["risiko_eur"], g["wert_eur"])

    # ---------- Kerzen ----------
    def offen(self, w: konfig.Wert, jetzt: pd.Timestamp) -> bool:
        """Börse offen (bei verzögerten Quellen entsprechend länger)."""
        s = SESSIONS[w.sitzung]
        return s.is_open(jetzt) or s.is_open(jetzt - pd.Timedelta(minutes=w.verzoegerung + self.frist))

    def starten(self, jetzt: pd.Timestamp) -> None:
        """Verlauf aus der Datenbank, fehlende Kerzen nachladen."""
        ab = jetzt - pd.Timedelta(days=self.tage)
        yahoo = {w.symbol: v for v, w in self.cfg.werte.items() if w.quelle == "yahoo"}
        try:
            neu = quellen.yahoo([*yahoo, "EURUSD=X"], self.takt, "7d" if self.kurz else "60d")
        except Exception as err:  # noqa: BLE001
            print(f"Yahoo beim Start: {err}", flush=True)
            neu = {}
        self._wechselkurs(neu.pop("EURUSD=X", None))
        for sym, d in neu.items():
            self._anhaengen(yahoo[sym], d, jetzt)
        for v, w in self.cfg.werte.items():
            if w.quelle == "binance":
                alt = self.j.kerzen(v, ab)
                self._binance_nachladen(v, alt.index[-1] if len(alt) else jetzt - pd.Timedelta(days=min(40, self.tage)), jetzt)
            self.kurse[v] = self.j.kerzen(v, ab)

    def _binance_nachladen(self, v: str, ab: pd.Timestamp, jetzt: pd.Timestamp) -> None:
        try:
            self._anhaengen(v, quellen.binance(self.cfg.werte[v].symbol, self.takt, ab), jetzt)
            self.fehler.pop(v, None)
        except RuntimeError as err:
            self.fehler[v] = str(err)

    def _wechselkurs(self, d: pd.DataFrame | None) -> None:
        if d is not None and len(d) and 0.5 < d["close"].iloc[-1] < 2:
            self.eur["USD"] = 1 / float(d["close"].iloc[-1])
            self.j.merke("eurusd_faktor", self.eur["USD"])

    def _anhaengen(self, v: str, d: pd.DataFrame, jetzt: pd.Timestamp) -> int:
        d = fertige_kerzen(d, jetzt, self.cfg.werte[v].verzoegerung, self.schritt)
        if d.empty:
            return 0
        alt = self.kurse.get(v)
        letzte = alt.index[-1] if alt is not None and len(alt) else None
        self.j.kerzen_sichern(v, d if letzte is None else d[d.index >= letzte - pd.Timedelta(hours=2)])
        if alt is not None and len(alt):
            x = pd.concat([alt, d])
            self.kurse[v] = x[~x.index.duplicated(keep="last")].sort_index().loc[jetzt - pd.Timedelta(days=self.tage):]
            return int((d.index > letzte).sum())
        self.kurse[v] = d
        return len(d)

    def holen(self, jetzt: pd.Timestamp) -> set[str]:
        """Neue fertige Kerzen einsammeln; Rückgabe: Werte mit neuen Kerzen."""
        neu: set[str] = set()
        if self.strom:
            for v, d in self.strom.abholen():
                if self._anhaengen(v, d, jetzt):
                    neu.add(v)
        for v, w in self.cfg.werte.items():     # Krypto: Lücken nach Abbrüchen schließen
            if w.quelle == "binance":
                d = self.kurse.get(v)
                if d is None or d.empty or jetzt - d.index[-1] > 2 * self.schritt + pd.Timedelta(seconds=40):
                    ab = d.index[-1] if d is not None and len(d) else jetzt - pd.Timedelta(days=min(40, self.tage))
                    self._binance_nachladen(v, ab, jetzt)
                    if v in self.kurse and len(self.kurse[v]) and (d is None or d.empty or self.kurse[v].index[-1] > ab):
                        neu.add(v)
        sek = int(self.schritt.total_seconds())
        block = int(jetzt.timestamp() // sek)
        if block != self.letzter_abruf and jetzt.timestamp() % sek >= (4 if self.kurz else 15):      # kurz nach dem Ende jeder Kerze
            self.letzter_abruf = block
            syms = {w.symbol: v for v, w in self.cfg.werte.items() if w.quelle == "yahoo" and self.offen(w, jetzt)}
            if syms:
                try:
                    daten = quellen.yahoo([*syms, "EURUSD=X"], self.takt, "5d" if self._luecke(syms, jetzt) else "1d")
                except Exception as err:  # noqa: BLE001 – Yahoo zeitweise nicht erreichbar
                    print(f"Yahoo: {err}", flush=True)
                    daten = {}
                self._wechselkurs(daten.pop("EURUSD=X", None))
                for sym, v in syms.items():
                    if sym in daten:
                        self.fehler.pop(v, None)
                        if self._anhaengen(v, daten[sym], jetzt):
                            neu.add(v)
                    else:
                        self.fehler[v] = "Yahoo liefert gerade keine Kurse"
        return neu

    def _luecke(self, syms: dict[str, str], jetzt: pd.Timestamp) -> bool:
        return any(v not in self.kurse or self.kurse[v].empty or jetzt - self.kurse[v].index[-1] > pd.Timedelta(hours=18) for v in syms.values())

    # ---------- Überwachung und Suche ----------
    def ueberwachen(self, neu: set[str]) -> None:
        for nr, (t, m) in list(self.lauf.items()):
            v = t.plan.id
            if v not in neu:
                continue
            seit = max([t.plan.start] + ([pd.Timestamp(m["groesse"]["zuletzt"]) + self.schritt] if m["groesse"].get("zuletzt") else []))
            d = self.kurse[v]
            d = d[d.index >= seit]
            vorher = len(t.ereignisse)
            tag = self._tage(v)
            for zeit, z in d.iterrows():
                f = self.f.get(v)
                richtung = self._richtung(f, zeit + self.schritt)
                if self.cfg.werte[v].sitzung != "crypto" and tag(zeit) != tag(t.plan.zeit - self.schritt):   # verkürzter Handelstag: nie über Nacht
                    (t._schluss if t.status == OFFEN else t._verfall)(zeit, *([z["open"]] if t.status == OFFEN else []), "Handelsschluss")
                    break
                neuer_tag = tag(zeit) != tag(zeit + self.schritt) or self._handelsende(v, zeit)
                t.kerze(zeit, z["open"], z["high"], z["low"], z["close"], richtung, neuer_tag)
                m["groesse"]["zuletzt"] = zeit.isoformat()
                if t.status not in (WARTET, OFFEN):
                    break
            if t.status in (WARTET, OFFEN):
                self.j.sichern(nr, t)
            else:
                self._abschliessen(nr, t, m)
            self.j.db.execute("UPDATE trades SET groesse=? WHERE nr=?", (json.dumps(m["groesse"]), nr)); self.j.db.commit()
            if not m["probe"]:
                for e in t.ereignisse[vorher:]:
                    self._push(t, f"{self.cfg.werte[v].name}: {e['text']}")

    def _tage(self, v: str):
        s = SESSIONS[self.cfg.werte[v].sitzung]
        plus = pd.Timedelta(hours=6) if self.cfg.werte[v].sitzung == "futures" else pd.Timedelta(0)
        return lambda t: (t.tz_convert(s.tz) + plus).date()

    def _handelsende(self, v: str, zeit: pd.Timestamp) -> bool:
        w = self.cfg.werte[v]
        s = SESSIONS[w.sitzung]
        if s.open is None:
            return False
        loc = (zeit + self.schritt).tz_convert(s.tz)
        ende = 17 * 60 if w.sitzung == "futures" else s.close.hour * 60 + s.close.minute
        return loc.hour * 60 + loc.minute == ende

    def _richtung(self, f: pd.DataFrame | None, ende: pd.Timestamp) -> float | None:
        if f is None or f.empty:
            return None
        k = int((f.index + pd.Timedelta(minutes=self.cfg.plan["kerze_minuten"])).searchsorted(ende, side="right")) - 1
        return float(f["richtung"].iloc[k]) if k >= 0 else None

    def _abschliessen(self, nr: int, t: Trade, m: dict) -> None:
        g = m["groesse"]
        self.w.offen = [o for o in self.w.offen if o.id != t.plan.id]
        self.lauf.pop(nr)
        if t.status != ZU:
            self.j.sichern(nr, t)
            return
        eur = t.r * t.plan.risiko * g["menge"] * g["eur_je_einheit"]
        kosten = (t.r_brutto - t.r) * t.plan.risiko * g["menge"] * g["eur_je_einheit"]
        self.w.neuer_tag(str(t.ende_zeit.tz_convert("Europe/Berlin").date()))
        self.w.gebucht(eur)
        self.j.sichern(nr, t, eur, kosten)
        self._waechter_sichern()

    def _waechter_sichern(self) -> None:
        self.j.merke("waechter", {"kapital": self.w.kapital, "tag": self.w.tag, "tages_ergebnis": self.w.tages_ergebnis, "serie": self.w.serie})

    def rechnen(self, werte: set[str]) -> set[str]:
        """Kennzahlen erneuern, wo eine neue Signalkerze fertig ist. Rückgabe: diese Werte."""
        m = self.cfg.plan["kerze_minuten"]
        aus = set()
        for v in sorted(werte):
            w, d = self.cfg.werte[v], self.kurse[v]
            ende5 = d.index[-1] + self.schritt
            grenze = ende5.floor(f"{m}min")                     # nur vollständige Signalkerzen
            alt = self.f.get(v)
            if alt is not None and len(alt) and alt.index[-1] + pd.Timedelta(minutes=m) >= grenze:
                continue
            f = kennzahlen(d[d.index < grenze], w.sitzung, m)
            if len(f) < 300:
                self.fehler[v] = "zu wenig Kursverlauf"
                continue
            self.f[v] = f
            self._datei(v)
            aus.add(v)
        return aus

    def suche(self, werte: set[str], jetzt: pd.Timestamp) -> list[int]:
        """In der letzten fertigen Signalkerze nach Setups suchen."""
        m = self.cfg.plan["kerze_minuten"]
        plaene = []
        for v in sorted(werte):
            w, f = self.cfg.werte[v], self.f[v]
            ende5 = f.index[-1] + pd.Timedelta(minutes=m)
            if not self.offen(w, jetzt) or jetzt - ende5 > pd.Timedelta(minutes=w.verzoegerung + self.frist):
                continue                                         # veraltete Kerzen: Anzeige ja, neue Signale nein
            tv = lambda t, wae=w.waehrung: self.kalender.minuten_bis(t, wae, self.cfg.plan["ereignis_minuten"])
            p, nein = suchen(f, w, self.cfg, nur_letzte=True, termin_von=tv)
            plaene += [x for _, x in p]
            for n in nein:
                self.j.signal(n["zeit"] + pd.Timedelta(minutes=m), v, n["setup"], n["seite"], None, "abgelehnt", n["grund"])
        neue = []
        for p in sorted(plaene, key=lambda x: (-x.score, -x.crv)):
            nr = self._annehmen(p, jetzt)
            if nr:
                neue.append(nr)
        return neue

    def _annehmen(self, p, jetzt: pd.Timestamp) -> int | None:
        w, k = self.cfg.werte[p.id], self.cfg.konto
        self.w.neuer_tag(str(jetzt.tz_convert("Europe/Berlin").date()))
        fx = self.eur[w.waehrung]
        nein = []
        if not fx:
            nein.append("kein Wechselkurs verfügbar")
        if p.id in self._quartalszahlen(jetzt):
            nein.append("heute Quartalszahlen")
        g = groesse(p.entry, p.stop, p.ziele, p.anteile, self.cfg.klassen[w.klasse], kapital=self.w.kapital, risiko_prozent=k["risiko_prozent"],
                    max_kapital_prozent=k["max_kapital_je_trade_prozent"], eur_je_einheit=fx or 1.0)
        if g.grund:
            nein.append(g.grund)
        andere = [o.id for o in self.w.offen]
        stunden = pd.DataFrame({v: self.kurse[v]["close"].resample("1h").last() for v in {p.id, *andere}}).pct_change(fill_method=None)
        nein += self.w.pruefen(Offen(p.id, p.seite, w.klasse, g.risiko_eur, g.wert_eur), korrelationen(stunden, p.zeit, p.id, andere))
        self.j.signal(p.zeit, p.id, p.setup, p.seite, p.score, "abgelehnt" if nein else "angenommen", "; ".join(nein) or None)
        if nein:
            return None
        t = Trade(p, self.cfg.kosten(w.klasse))
        probe = (w.klasse, p.setup) not in self.frei
        gr = {**asdict(g), "eur_je_einheit": fx}
        umfeld = {"lage": marktlage(self.f[p.id].iloc[-1]), "maerkte": self.stimmung(), "alter_min": rund((jetzt - p.zeit).total_seconds() / 60, 3)}
        nr = self.j.neu(t, probe, VERSION, gr, umfeld)
        self.lauf[nr] = (t, {"groesse": gr, "umfeld": umfeld, "probe": probe, "version": VERSION})
        self.w.offen.append(self._offen(t, gr))
        if not probe:
            self._push(t, f"{'LONG' if p.seite > 0 else 'SHORT'} {w.name}: Einstieg {rund(p.entry)}, Stop {rund(p.stop)}, Ziel {rund(p.ziele[0])}")
        return nr

    def _push(self, t: Trade, text: str) -> None:
        try:
            self.senden("Daytrading (Spielgeld)", text, tags=["bar_chart"], priority=4, click=f"{notify.APP_URL}#day")
        except Exception as err:  # noqa: BLE001
            print(f"Push: {err}", flush=True)

    def _quartalszahlen(self, jetzt: pd.Timestamp) -> set[str]:
        for pfad in (self.site / "ki_quartale.json", ROOT / "app" / "ki_quartale.json"):
            try:
                d = json.loads(pfad.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            sym = {w.symbol: v for v, w in self.cfg.werte.items()}
            heute = jetzt.tz_convert("Europe/Berlin").date()
            return {sym[x["symbol"]] for x in d.get("termine", []) if x.get("symbol") in sym and pd.Timestamp(x["zeit"]).date() == heute}
        return set()

    # ---------- Ausgabe ----------
    def stimmung(self) -> dict[str, int]:
        x = [marktlage(f.iloc[-1]) for f in self.f.values()]
        return {k: x.count(k) for k in ("bullisch", "bärisch", "seitwärts")}

    def kurs(self, v: str, jetzt: pd.Timestamp) -> dict:
        """Aktueller Kurs mit ehrlicher Herkunft: live, verzögert oder letzter Stand."""
        w, d = self.cfg.werte[v], self.kurse.get(v)
        if self.strom and v in self.strom.kurs and time.time() - self.strom.kurs[v][1] < 90:
            k, t = self.strom.kurs[v]
            return {"kurs": rund(k, 8), "zeit": int(t), "art": "live", "quelle": "Binance"}
        if w.markt == "de":
            try:
                q = json.loads(QUOTES.read_text(encoding="utf-8")).get(v)
            except (OSError, ValueError):
                q = None
            if q and time.time() - q["time"] < 240:
                return {"kurs": q["last"], "zeit": q["time"], "art": "live", "quelle": "Tradegate"}
        if d is None or d.empty:
            return {"kurs": None, "zeit": None, "art": "keine", "quelle": w.quelle}
        ende = d.index[-1] + self.schritt
        alter = (jetzt - ende).total_seconds() / 60
        art = "letzter Stand" if not self.offen(w, jetzt) or alter > w.verzoegerung + self.frist else "verzögert"
        return {"kurs": rund(float(d["close"].iloc[-1]), 8), "zeit": int(ende.timestamp()), "art": art, "quelle": "Binance" if w.quelle == "binance" else "Yahoo"}

    def _markt(self, v: str, jetzt: pd.Timestamp) -> dict:
        w, f = self.cfg.werte[v], self.f.get(v)
        aus = {"id": v, "symbol": w.symbol, "name": w.name, "klasse": w.klasse, "waehrung": w.waehrung, "verzoegerung": w.verzoegerung, "offen": SESSIONS[w.sitzung].is_open(jetzt), **self.kurs(v, jetzt),
               "fehler": self.fehler.get(v)}
        if f is None:
            return aus
        z = f.iloc[-1]
        aus |= {"lage": marktlage(z), "richtung": rund(z["richtung"]), "ebenen": {e: rund(z[f"r_{e}"]) for e in ebenen(self.cfg.plan["kerze_minuten"])}, "rsi": rund(z["rsi"], 3),
                "rvol": rund(z["rvol"], 3), "vola": rund(z["atr_rel"], 3), "atr_prozent": rund(z["atr"] / z["close"] * 100, 3), "struktur": int(z["struktur"]),
                "delta": rund(z["delta"], 3), "bewegung": self._bewegung(v), "stand": int((f.index[-1] + pd.Timedelta(minutes=self.cfg.plan["kerze_minuten"])).timestamp())}
        d = self.kurse[v]["close"]
        t24 = d[d.index <= d.index[-1] - pd.Timedelta(hours=24)]
        aus["veraenderung"] = rund(float(d.iloc[-1] / (t24.iloc[-1] if w.klasse == "krypto" and len(t24) else z["vt_schluss"]) - 1), 4)
        return aus

    def _bewegung(self, v: str) -> list | None:
        """Mittlere Bewegung je Haltedauer (Minuten, Anteil) aus den letzten Handelstagen – Grundlage für die sinnvolle Haltedauer."""
        if not self.kurz:
            return None
        c = np.log(self.kurse[v]["close"])
        t = c.index.asi8 // 10**6 if c.index.unit == "us" else c.index.asi8 // {"ns": 10**9, "ms": 10**3, "s": 1}[c.index.unit]
        x = c.to_numpy()
        aus = []
        for m in (1, 2, 3, 5):
            ok = (t[m:] - t[:-m]) == 60 * m            # nur lückenlose Abschnitte, nichts über Nacht
            aus.append([m, rund(float(np.abs(x[m:] - x[:-m])[ok].mean()), 3) if ok.any() else None])
        return aus

    def _datei(self, v: str, kerzen: int = 160) -> None:
        """Kerzen und Linien für die Trade-Analyse."""
        f = self.f[v].tail(kerzen)
        z = f.iloc[-1]
        spalten = ["open", "high", "low", "close", "volume", "vwap", "ema9", "ema20", "ema50", "ema200"]
        marken = [{"name": MARKEN[k], "kurs": rund(float(z[k]), 8)} for k in MARKEN if k in z and np.isfinite(z[k])]
        zonen = [{"art": n, "von": rund(float(z[a + "_u"]), 8), "bis": rund(float(z[a + "_o"]), 8)} for a, n in
                 (("fvg_auf", "Kurslücke unter dem Kurs"), ("fvg_ab", "Kurslücke über dem Kurs"), ("ob_auf", "Order Block unten"), ("ob_ab", "Order Block oben")) if np.isfinite(z[a + "_o"])]
        bein = {"hoch": float(z["ph"]), "tief": float(z["pl"])}
        fib = [{"name": f"Fibonacci {str(q * 100).replace('.', ',')} %", "kurs": rund(bein["tief"] + (bein["hoch"] - bein["tief"]) * (1 - q), 8)} for q in (.382, .5, .618)] if np.isfinite(bein["hoch"]) and np.isfinite(bein["tief"]) else []
        doc = {"id": v, "minuten": self.cfg.plan["kerze_minuten"], "kerzen": [[int(t.timestamp()), *(rund(float(x), 8) if np.isfinite(x) else None for x in r)] for t, r in zip(f.index, f[spalten].to_numpy(float))],
               "spalten": ["zeit", *spalten], "marken": marken, "zonen": zonen, "fibonacci": fib, "delta": [rund(x, 3) for x in f["delta"].tail(24)] if "delta" in f and f["delta"].notna().any() else None,
               "macd": rund(float(z["macd_h"] / z["atr"]), 3), "bollinger": [rund(float(z["bb_u"]), 8), rund(float(z["bb_o"]), 8)]}
        self._schreiben(self.site / "dt" / f"{self.modus}_{v}.json", doc)

    def _schreiben(self, pfad: Path, doc: dict) -> None:
        if not self.box:
            return
        pfad.parent.mkdir(parents=True, exist_ok=True)
        tmp = pfad.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.box.seal(doc), separators=(",", ":")), encoding="utf-8")
        tmp.replace(pfad)

    def _signal(self, nr: int, t: Trade, m: dict, jetzt: pd.Timestamp) -> dict:
        p, w = t.plan, self.cfg.werte[t.plan.id]
        k = self.kurs(p.id, jetzt)
        # Ist der Einstieg mit dem jetzigen Kurs noch sinnvoll?
        hinweis = None
        if t.status == WARTET and k["kurs"] and k["art"] == "live":
            fx = 1.0
            if p.seite * (k["kurs"] - p.stop) * fx <= 0:
                hinweis = "Der aktuelle Kurs liegt schon hinter dem Stop: nicht mehr einsteigen"
        gewinn = t.r + t.rest * p.seite * (k["kurs"] - t.einstieg) / p.risiko if t.status == OFFEN and k["kurs"] else None
        return {"nr": nr, "id": p.id, "symbol": p.symbol, "name": w.name, "klasse": self.cfg.klassen[w.klasse]["name"], "klasse_key": w.klasse, "waehrung": w.waehrung, "setup": SETUPS[p.setup], "seite": p.seite,
                "probe": m["probe"], "version": m["version"], "zeit": int(p.zeit.timestamp()), "kurs": k, "entry": rund(p.entry, 8), "zone": [rund(x, 8) for x in p.zone], "stop_start": rund(p.stop, 8),
                "stop": rund(t.stop, 8), "ziele": [rund(x, 8) for x in p.ziele], "anteile": p.anteile, "erreicht": t.ziel, "crv": p.crv, "score": p.score,
                "teile": [{"name": NAMEN[a], "punkte": b, "von": self._max(a)} for a, b in p.teile.items()], "gruende": p.gruende, "risiken": p.risiken,
                "orderart": p.orderart, "zeitrahmen": "1 Minute, Richtung aus 5 Minuten bis 1 Stunde" if self.kurz else "15 Minuten, Richtung aus 15 Minuten bis 4 Stunden",
                "haltedauer_max_min": p.max_kerzen * p.minuten, "gueltig_bis": int((p.start + p.gueltig * self.schritt).timestamp()), "status": t.status, "einstieg": rund(t.einstieg, 8), "r_jetzt": rund(gewinn, 3),
                "groesse": m["groesse"], "umfeld": m["umfeld"], "hinweis": hinweis, "ereignisse": [{"zeit": int(e["zeit"].timestamp()), "text": e["text"], "art": e["art"]} for e in t.ereignisse[-8:]]}

    @staticmethod
    def _max(name: str) -> int:
        from .setups import GEWICHTE

        return GEWICHTE[name]

    def leistung(self) -> dict:
        n = self.j.db.execute("SELECT COUNT(*) FROM trades WHERE status IN ('geschlossen','verfallen')").fetchone()[0]
        if n != getattr(self, "_l_n", None):        # nur neu rechnen, wenn ein Trade dazukam
            self._l_n, self._l = n, self._leistung()
        return self._l

    def _leistung(self) -> dict:
        x = [t for t in self.j.fertige() if t["status"] == ZU]
        start = float(self.cfg.konto["kapital_eur"])
        aus = {"start": start, "stand": rund(self.w.kapital), "trades": len(x), "letzte": [], "gruppen": {}, "kurve": []}
        verfallen = self.j.db.execute("SELECT COUNT(*) FROM trades WHERE status='verfallen'").fetchone()[0]
        aus["verfallen"] = verfallen
        if not x:
            return aus
        d = pd.DataFrame([{"id": t["id"], "klasse": self.cfg.werte[t["id"]].klasse if t["id"] in self.cfg.werte else "?", "setup": t["setup"], "seite": t["seite"], "zeit": pd.Timestamp(t["zeit"]),
                           "status": ZU, "score": t["plan"]["score"], "crv": t["plan"]["crv"], "r": t["r"], "r_brutto": t["verlauf"]["r_brutto"], "lage": t["umfeld"]["lage"], "eur": t["eur"], "ende": t["ende"],
                           "atr_rel": t["plan"]["werte"].get("atr_rel"), "rvol": t["plan"]["werte"].get("rvol")} for t in x])
        aus["kennwerte"] = {k: rund(v, 4) for k, v in kennwerte(d).items()}
        aus["crv_mittel"] = rund(float(d["crv"].mean()), 3)
        s = d.sort_values("ende")
        kurve = start + s["eur"].cumsum()
        aus["max_rueckgang"] = rund(float((np.r_[start, kurve] / np.maximum.accumulate(np.r_[start, kurve]) - 1).min()), 4)
        aus["kurve"] = [[int(pd.Timestamp(a).timestamp()), rund(b)] for a, b in zip(s["ende"], kurve)][-400:]
        g = gruppen(d, self.cfg)
        g["Setup"] = [{"name": SETUPS[n], **{q: kennwerte(h)[q] for q in ("trades", "erwartung_r", "trefferquote", "profit_factor")}} for n, h in d.groupby("setup")]
        aus["gruppen"] = {k: [{a: rund(b, 4) if isinstance(b, float) else b for a, b in z.items()} for z in v] for k, v in g.items()}
        aus["letzte"] = [{"nr": t["nr"], "id": t["id"], "name": self.cfg.werte[t["id"]].name if t["id"] in self.cfg.werte else t["id"], "setup": SETUPS[t["setup"]], "seite": t["seite"], "zeit": int(pd.Timestamp(t["zeit"]).timestamp()),
                          "ende": int(pd.Timestamp(t["ende"]).timestamp()), "r": rund(t["r"], 3), "eur": rund(t["eur"], 4), "kosten": rund(t["kosten_eur"], 3), "grund": t["verlauf"]["grund"], "probe": bool(t["probe"]),
                          "einstieg": rund(t["verlauf"]["einstieg"], 8), "ausstieg": rund(t["verlauf"]["ausstieg"], 8), "score": t["plan"]["score"], "version": t["version"], "beste": rund(t["verlauf"]["beste"], 3)} for t in x[:60]]
        return aus

    def ausgabe(self, jetzt: pd.Timestamp) -> dict:
        alle = [self._signal(nr, t, m, jetzt) for nr, (t, m) in self.lauf.items()]
        alle.sort(key=lambda s: (-s["score"], -s["crv"]))
        signale, proben = [s for s in alle if not s["probe"]], [s for s in alle if s["probe"]]
        bald = (jetzt - pd.Timedelta(hours=1)).isoformat()
        ab = self.j.db.execute("SELECT zeit,id,setup,seite,score,grund FROM signale WHERE entscheidung='abgelehnt' ORDER BY nr DESC LIMIT 15").fetchall()
        k = self.cfg.konto
        return {"updated": int(jetzt.timestamp()), "modus": self.modus, "version": VERSION, "kein_trade": None if signale else KEIN_TRADE, "freigegeben": len(self.frei), "signale": signale, "proben": proben,
                "maerkte": [self._markt(v, jetzt) for v in self.cfg.werte],
                "termine": [t for t in self.kalender.termine or [] if t["zeit"] >= bald][:12], "kalender_bekannt": self.kalender.bekannt(),
                "abgelehnt": [{"zeit": a, "id": b, "setup": SETUPS[c], "seite": d, "score": e, "grund": f} for a, b, c, d, e, f in ab],
                "waechter": {"kapital": rund(self.w.kapital), "heute": rund(self.w.tages_ergebnis, 4), "limit": rund(self.w.kapital * k["tagesverlust_prozent"] / 100), "serie": self.w.serie,
                             "offenes_risiko": rund(sum(o.risiko_eur for o in self.w.offen), 4), "risiko_grenze": rund(self.w.kapital * k["gesamtrisiko_prozent"] / 100), "positionen": len(self.w.offen),
                             "max_positionen": k["max_positionen"], "gesperrt": self.w.tages_ergebnis <= -self.w.kapital * k["tagesverlust_prozent"] / 100 or self.w.serie >= k["verlustserie"]},
                "klassen": self.cfg.klassen, "konto": k, "leistung": self.leistung(), "usd_eur": rund(self.eur["USD"]), "strom": bool(self.strom and any(time.time() - t < 90 for _, t in self.strom.kurs.values()))}

    def runde(self, jetzt: pd.Timestamp) -> None:
        self.kalender.aktualisieren()
        self.w.neuer_tag(str(jetzt.tz_convert("Europe/Berlin").date()))
        neu = self.holen(jetzt)
        frisch = self.rechnen(neu)
        self.ueberwachen(neu)              # erst laufende Trades, dann neue Signale
        self.suche(frisch, jetzt)
        self._schreiben(self.site / f"daytrading_{self.modus}.json", self.ausgabe(jetzt))


def main(argv: list[str] | None = None) -> int:
    import sys

    modus = (argv or sys.argv[1:] or ["kurz"])[0]
    box = None
    pw, salt = os.environ.get("APP_PASSPHRASE"), os.environ.get("TA_EXPORT_SALT_B64")
    if pw and salt:
        import base64

        from ..crypto_box import Box

        box = Box(pw, salt=base64.b64decode(salt))
    cfg = konfig.load().als(modus)
    strom = BinanceStrom({v: w.symbol for v, w in cfg.werte.items() if w.quelle == "binance"}, cfg.plan["verlauf_minuten"])
    d = Dienst(cfg, box=box, strom=strom)
    jetzt = pd.Timestamp.now(tz="UTC")
    d.starten(jetzt)
    strom.start()
    frisch = d.rechnen(set(d.kurse))
    d.ueberwachen(set(d.kurse))
    d.suche(frisch, jetzt)
    print(f"Daytrading {modus}: {len(d.kurse)} von {len(cfg.werte)} Werten, freigegebene Setups: {len(d.frei)}, Ausgabe {'an' if box else 'aus (APP_PASSPHRASE/Salz fehlt)'}", flush=True)
    pause = 5.0 if d.kurz else 30.0
    while True:
        start = time.time()
        try:
            d.runde(pd.Timestamp.now(tz="UTC"))
        except Exception as err:  # noqa: BLE001 – der Dienst läuft weiter
            import traceback

            traceback.print_exc()
            print(f"Fehler: {err}", flush=True)
        time.sleep(max(1.0, pause - (time.time() - start)))


if __name__ == "__main__":
    raise SystemExit(main())
