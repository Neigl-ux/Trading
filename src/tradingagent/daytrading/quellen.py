"""Kerzen aus kostenlosen Quellen: Binance (Krypto, mit aktivem Kaufvolumen) und Yahoo (alles andere)."""
from __future__ import annotations

import io
import zipfile

import pandas as pd
import requests

BINANCE = ("https://api.binance.com", "https://data-api.binance.vision")   # die zweite Adresse liefert nur Marktdaten und geht auch aus den USA
ARCHIV = "https://data.binance.vision/data/spot/monthly/klines/{s}/{i}/{s}-{i}-{m}.zip"
SPALTEN = ["t", "open", "high", "low", "close", "volume", "te", "q", "n", "buy", "bq", "x"]


def _binance_frame(rows) -> pd.DataFrame:
    d = pd.DataFrame(rows, columns=SPALTEN)
    t = pd.to_numeric(d["t"])
    d.index = pd.to_datetime(t.where(t < 1e14, t // 1000), unit="ms", utc=True).rename("ts")   # seit 2025 im Archiv in Mikrosekunden
    return d[["open", "high", "low", "close", "volume", "buy"]].astype(float)


def binance(symbol: str, intervall: str = "5m", start: pd.Timestamp | None = None, http: requests.Session | None = None) -> pd.DataFrame:
    http = http or requests.Session()
    fehler: Exception | None = None
    for basis in BINANCE:
        teile, ab = [], start
        try:
            while True:
                p = {"symbol": symbol, "interval": intervall, "limit": 1000}
                if ab is not None:
                    p["startTime"] = int(ab.timestamp() * 1000)
                r = http.get(f"{basis}/api/v3/klines", params=p, timeout=20)
                r.raise_for_status()
                rows = r.json()
                if rows:
                    teile.append(_binance_frame(rows))
                if ab is None or len(rows) < 1000:
                    break
                ab = teile[-1].index[-1] + pd.Timedelta(minutes=1)
            if teile:
                return pd.concat(teile)
        except (requests.RequestException, ValueError) as err:
            fehler = err
    raise RuntimeError(f"Binance {symbol}: {fehler or 'keine Daten'}")


def binance_archiv(symbol: str, monate: list[str], intervall: str = "5m") -> pd.DataFrame:
    teile = []
    for m in monate:
        r = requests.get(ARCHIV.format(s=symbol, m=m, i=intervall), timeout=60)
        if r.status_code != 200:
            continue
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            d = pd.read_csv(z.open(z.namelist()[0]), header=None, names=SPALTEN)
        teile.append(_binance_frame(d[pd.to_numeric(d["t"], errors="coerce").notna()]))
    return pd.concat(teile) if teile else pd.DataFrame()


def _yahoo_teil(teil: list[str], intervall: str, **kw) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    aus = {}
    raw = yf.download(teil, interval=intervall, group_by="ticker", auto_adjust=False, threads=2, progress=False, prepost=False, **kw)
    for s in teil:
        try:
            d = raw[s].dropna(subset=["Close"])
        except KeyError:
            continue
        if len(d):
            d = d.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].astype(float)
            d.index = d.index.tz_convert("UTC").rename("ts")
            aus[s] = d
    return aus


def _yahoo_alle(symbole: list[str], intervall: str, **kw) -> dict[str, pd.DataFrame]:
    """Sammelabruf. Fehlende Werte werden einmal einzeln nachgeholt; was dann fehlt, fehlt im Ergebnis (nie erfunden)."""
    aus: dict[str, pd.DataFrame] = {}
    for k in range(0, len(symbole), 25):
        aus |= _yahoo_teil(symbole[k:k + 25], intervall, **kw)
    fehlt = [s for s in symbole if s not in aus]
    for s in fehlt if len(fehlt) <= 5 else []:          # fehlt fast alles, ist die Quelle gestört: nicht nachbohren
        aus |= _yahoo_teil([s], intervall, **kw)
    return aus


def yahoo(symbole: list[str], intervall: str = "5m", zeitraum: str = "60d") -> dict[str, pd.DataFrame]:
    return _yahoo_alle(symbole, intervall, period=zeitraum)


def yahoo_zeitraum(symbole: list[str], intervall: str, von: pd.Timestamp, bis: pd.Timestamp) -> dict[str, pd.DataFrame]:
    return _yahoo_alle(symbole, intervall, start=von.strftime("%Y-%m-%d"), end=bis.strftime("%Y-%m-%d"))
