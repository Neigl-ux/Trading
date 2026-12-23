"""Datenablage des Daytrading-Bereichs (eigene SQLite-Datei, getrennt von den übrigen Kursdaten).

  kerzen      5-Minuten-Kerzen; wächst über die 60 Tage hinaus, die Yahoo liefert
  signale     jede Entscheidung: angenommen oder abgelehnt, mit Grund
  trades      jeder Trade mit Plan, Verlauf und Ergebnis (Spielgeld)
  zustand     Konto und Risikokontrolle
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, fields
from pathlib import Path

import pandas as pd

from .setups import Plan
from .verlauf import Trade

SCHEMA = """
CREATE TABLE IF NOT EXISTS kerzen (id TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, b REAL, PRIMARY KEY (id, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS signale (nr INTEGER PRIMARY KEY, zeit TEXT, id TEXT, setup TEXT, seite INTEGER, score INTEGER, entscheidung TEXT, grund TEXT);
CREATE TABLE IF NOT EXISTS trades (nr INTEGER PRIMARY KEY, id TEXT, setup TEXT, seite INTEGER, zeit TEXT, status TEXT, probe INTEGER, version TEXT,
  plan TEXT, verlauf TEXT, groesse TEXT, umfeld TEXT, r REAL, eur REAL, kosten_eur REAL, ende TEXT);
CREATE INDEX IF NOT EXISTS trades_status ON trades (status);
CREATE TABLE IF NOT EXISTS zustand (name TEXT PRIMARY KEY, wert TEXT);
"""


def _json(x):
    if isinstance(x, pd.Timestamp):
        return x.isoformat()
    if hasattr(x, "item"):
        return x.item()
    raise TypeError(type(x))


def trade_zu_json(t: Trade) -> tuple[str, str]:
    d = asdict(t)
    plan = d.pop("plan")
    return json.dumps(plan, default=_json, ensure_ascii=False), json.dumps(d, default=_json, ensure_ascii=False)


def trade_aus_json(plan: str, verlauf: str) -> Trade:
    p, v = json.loads(plan), json.loads(verlauf)
    p["zeit"], p["zone"] = pd.Timestamp(p["zeit"]), tuple(p["zone"])
    t = Trade(Plan(**p), v["kosten"])
    for f in fields(Trade):
        if f.name in v:
            setattr(t, f.name, v[f.name])
    for k in ("einstieg_zeit", "ende_zeit"):
        if getattr(t, k):
            setattr(t, k, pd.Timestamp(getattr(t, k)))
    for e in t.ereignisse:
        e["zeit"] = pd.Timestamp(e["zeit"])
    return t


class Journal:
    def __init__(self, pfad: str | Path):
        self.db = sqlite3.connect(str(pfad), timeout=30)
        self.db.executescript("PRAGMA journal_mode=WAL;" + SCHEMA)

    # Kerzen
    def kerzen_sichern(self, vid: str, d: pd.DataFrame) -> None:
        b = d["buy"] if "buy" in d else [None] * len(d)
        rows = [(vid, int(t.timestamp()), *map(float, r), None if q is None or q != q else float(q))
                for t, r, q in zip(d.index, d[["open", "high", "low", "close", "volume"]].to_numpy(), b)]
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO kerzen VALUES (?,?,?,?,?,?,?,?)", rows)

    def kerzen(self, vid: str, ab: pd.Timestamp | None = None) -> pd.DataFrame:
        d = pd.read_sql_query("SELECT ts, o AS open, h AS high, l AS low, c AS close, v AS volume, b AS buy FROM kerzen WHERE id=? AND ts>=? ORDER BY ts",
                              self.db, params=(vid, int(ab.timestamp()) if ab is not None else 0))
        d.index = pd.to_datetime(d.pop("ts"), unit="s", utc=True).rename("ts")
        return d.drop(columns="buy") if d["buy"].isna().all() else d

    # Entscheidungen und Trades
    def signal(self, zeit, vid, setup, seite, score, entscheidung, grund) -> None:
        with self.db:
            self.db.execute("INSERT INTO signale (zeit,id,setup,seite,score,entscheidung,grund) VALUES (?,?,?,?,?,?,?)",
                            (zeit.isoformat(), vid, setup, seite, score, entscheidung, grund))

    def neu(self, t: Trade, probe: bool, version: str, groesse: dict, umfeld: dict) -> int:
        p, v = trade_zu_json(t)
        with self.db:
            return self.db.execute("INSERT INTO trades (id,setup,seite,zeit,status,probe,version,plan,verlauf,groesse,umfeld) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                   (t.plan.id, t.plan.setup, t.plan.seite, t.plan.zeit.isoformat(), t.status, int(probe), version, p, v,
                                    json.dumps(groesse, default=_json), json.dumps(umfeld, default=_json, ensure_ascii=False))).lastrowid

    def sichern(self, nr: int, t: Trade, eur: float | None = None, kosten: float | None = None) -> None:
        with self.db:
            self.db.execute("UPDATE trades SET status=?, verlauf=?, r=?, eur=?, kosten_eur=?, ende=? WHERE nr=?",
                            (t.status, trade_zu_json(t)[1], t.r, eur, kosten, t.ende_zeit.isoformat() if t.ende_zeit else None, nr))

    def offene(self) -> list[tuple[int, Trade, dict]]:
        return [(n, trade_aus_json(p, v), {"groesse": json.loads(g), "umfeld": json.loads(u), "probe": bool(pr), "version": ver})
                for n, p, v, g, u, pr, ver in self.db.execute("SELECT nr,plan,verlauf,groesse,umfeld,probe,version FROM trades WHERE status IN ('wartet','offen') ORDER BY nr")]

    def fertige(self, anzahl: int = 100_000) -> list[dict]:
        aus = []
        for r in self.db.execute("SELECT nr,id,setup,seite,zeit,probe,version,plan,verlauf,groesse,umfeld,r,eur,kosten_eur,ende,status FROM trades "
                                 "WHERE status IN ('geschlossen','verfallen') ORDER BY ende DESC LIMIT ?", (anzahl,)):
            k = dict(zip("nr id setup seite zeit probe version plan verlauf groesse umfeld r eur kosten_eur ende status".split(), r))
            for x in ("plan", "verlauf", "groesse", "umfeld"):
                k[x] = json.loads(k[x])
            aus.append(k)
        return aus

    def lies(self, name: str, sonst=None):
        r = self.db.execute("SELECT wert FROM zustand WHERE name=?", (name,)).fetchone()
        return json.loads(r[0]) if r else sonst

    def merke(self, name: str, wert) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO zustand VALUES (?,?)", (name, json.dumps(wert, default=_json, ensure_ascii=False)))
