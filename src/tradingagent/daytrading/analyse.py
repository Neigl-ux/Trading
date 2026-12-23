"""Kennzahlen je Kerze (Standard: 5 Minuten, möglich sind auch 15). Jede Zeile benutzt nur Kerzen, die zu diesem Zeitpunkt abgeschlossen waren.

Eingang: Kerzen (open, high, low, close, volume, optional buy = aktives Kaufvolumen) mit Startzeit in UTC.
Längere Zeitebenen (15m bis 4h) werden daraus gebildet; ihr Wert gilt erst ab dem Ende der jeweiligen Kerze.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.sessions import SESSIONS
from ..strategies import macd, rsi

REGEL = {"5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h"}
LANG = {"15m": 1, "30m": 2, "1h": 3, "4h": 2}        # Gewichte: höhere Ebenen bestimmen die Richtung; zusammen 8
KURZ = {"5m": 1, "15m": 2, "30m": 3, "1h": 2}        # bei 1-Minuten-Signalen
PIVOT = 3                                           # Hoch/Tief gilt, wenn je 3 Kerzen links und rechts niedriger/höher sind
ERSTE_MINUTEN = 30                                  # Eröffnungsspanne


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def saeubern(df: pd.DataFrame) -> pd.DataFrame:
    """Offensichtliche Fehlkurse entfernen: Nullkurse, unmögliche Kerzen, einzelne Sprünge um mehr als 25 %, die sofort zurückgehen."""
    d = df[~df.index.duplicated(keep="last")].sort_index()
    p = d[["open", "high", "low", "close"]]
    ok = (p > 0).all(axis=1) & np.isfinite(p).all(axis=1) & (d["high"] >= p.max(axis=1) - 1e-12) & (d["low"] <= p.min(axis=1) + 1e-12)
    d = d[ok]
    med = d["close"].rolling(7, center=True, min_periods=3).median()
    return d[(d["close"] / med - 1).abs().fillna(0) < 0.25]


def _sitzung(idx: pd.DatetimeIndex, sitzung: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Handelstag, Minuten seit Handelsbeginn, Minuten bis Handelsende (rund um die Uhr: sehr groß)."""
    s = SESSIONS[sitzung]
    loc = idx.tz_convert(s.tz)
    if sitzung == "futures":            # Handelstag beginnt um 18:00 Uhr New Yorker Zeit
        loc = loc + pd.Timedelta(hours=6)
    tag = loc.strftime("%Y-%m-%d").to_numpy()
    minute = np.asarray(loc.hour * 60 + loc.minute)
    if s.open is None or sitzung == "futures":
        ende = np.full(len(idx), 17 * 60 + 6 * 60) - minute if sitzung == "futures" else np.full(len(idx), 10_000)
        return tag, minute, ende
    auf, zu = s.open.hour * 60 + s.open.minute, s.close.hour * 60 + s.close.minute
    return tag, minute - auf, zu - minute


def _ueblich(s: pd.Series, seit: np.ndarray, tage: int = 10, mind: int = 5) -> pd.Series:
    """Mittel derselben Uhrzeit an den letzten `tage` Handelstagen (ohne heute)."""
    vor = s.groupby(seit).shift()
    def fenster(x: pd.Series) -> pd.Series:
        k = x.groupby(seit).cumsum()
        return k - k.groupby(seit).shift(tage).fillna(0)
    n = fenster(vor.notna().astype(float))
    return (fenster(vor.fillna(0)) / n).where(n >= mind)


def _pivots(h: np.ndarray, l: np.ndarray, k: int = PIVOT) -> tuple[np.ndarray, np.ndarray]:
    """Bestätigte Hochs und Tiefs, eingetragen an der Kerze der Bestätigung (k Kerzen später)."""
    n = len(h)
    ph, pl = np.full(n, np.nan), np.full(n, np.nan)
    if n < 2 * k + 1:
        return ph, pl
    wh = np.lib.stride_tricks.sliding_window_view(h, 2 * k + 1)
    wl = np.lib.stride_tricks.sliding_window_view(l, 2 * k + 1)
    hi, lo = wh[:, k] >= wh.max(axis=1), wl[:, k] <= wl.min(axis=1)
    ph[2 * k:][hi] = wh[hi, k]
    pl[2 * k:][lo] = wl[lo, k]
    return ph, pl


def _letzte_zwei(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    s = pd.Series(x)
    nur = s.dropna()
    return s.ffill().to_numpy(), nur.shift().reindex(s.index).ffill().to_numpy()


def _profil(df: pd.DataFrame, tag: np.ndarray, faecher: int = 24) -> pd.DataFrame:
    """Volumenprofil des vorherigen Handelstags: meistgehandelter Kurs (POC) und Bereich mit 70 % des Volumens."""
    rows = {}
    tp = ((df["high"] + df["low"] + df["close"]) / 3).to_numpy()
    vol = df["volume"].to_numpy()
    for t, idx in pd.Series(np.arange(len(df))).groupby(tag):
        i = idx.to_numpy()
        lo, hi = df["low"].to_numpy()[i].min(), df["high"].to_numpy()[i].max()
        if vol[i].sum() <= 0 or hi <= lo:
            rows[t] = (np.nan, np.nan, np.nan)
            continue
        v, kanten = np.histogram(tp[i], bins=faecher, range=(lo, hi), weights=vol[i])
        a = b = int(v.argmax())
        summe = v[a]
        while summe < 0.7 * v.sum():
            links, rechts = (v[a - 1] if a > 0 else -1), (v[b + 1] if b < faecher - 1 else -1)
            if links >= rechts:
                a -= 1; summe += links
            else:
                b += 1; summe += rechts
        m = int(v.argmax())
        rows[t] = ((kanten[m] + kanten[m + 1]) / 2, kanten[b + 1], kanten[a])
    p = pd.DataFrame.from_dict(rows, orient="index", columns=["poc", "vah", "val"]).sort_index().shift()
    return p.reindex(tag).set_index(df.index)


def _zonen(o, h, l, c, a) -> dict[str, np.ndarray]:
    """Kurslücken (Fair Value Gaps) und Order Blocks: jüngste noch offene Zone unter bzw. über dem Kurs."""
    n = len(c)
    out = {k: np.full(n, np.nan) for k in ("fvg_auf_u", "fvg_auf_o", "fvg_ab_u", "fvg_ab_o", "ob_auf_u", "ob_auf_o", "ob_ab_u", "ob_ab_o")}
    fa = fb = oa = ob = None
    for i in range(n):
        if i >= 3 and np.isfinite(a[i]):
            if l[i] - h[i - 2] > 0.25 * a[i]:
                fa = (h[i - 2], l[i])
            if l[i - 2] - h[i] > 0.25 * a[i]:
                fb = (h[i], l[i - 2])
            if c[i] - c[i - 2] > 1.5 * a[i] and c[i - 2] < o[i - 2]:   # letzte fallende Kerze vor einem kräftigen Anstieg
                oa = (l[i - 2], h[i - 2])
            if c[i - 2] - c[i] > 1.5 * a[i] and c[i - 2] > o[i - 2]:
                ob = (l[i - 2], h[i - 2])
        # Zone gilt als verbraucht, wenn der Schlusskurs durch sie hindurch ist
        if fa and c[i] < fa[0]: fa = None
        if fb and c[i] > fb[1]: fb = None
        if oa and c[i] < oa[0]: oa = None
        if ob and c[i] > ob[1]: ob = None
        for k, z in (("fvg_auf", fa), ("fvg_ab", fb), ("ob_auf", oa), ("ob_ab", ob)):
            if z:
                out[k + "_u"][i], out[k + "_o"][i] = z
    return out


def _ebene(df: pd.DataFrame, regel: str, sitzung: str) -> pd.Series:
    """Richtung einer längeren Zeitebene (+1 aufwärts, −1 abwärts, 0 unklar), gültig ab Kerzenende."""
    tz = SESSIONS[sitzung].tz
    offset = "30min" if sitzung == "us" and regel in ("1h", "4h") else None
    g = df[["close"]].tz_convert(tz).resample(regel, label="right", closed="left", offset=offset).last().dropna()
    e20, e50 = g["close"].ewm(span=20, adjust=False, min_periods=20).mean(), g["close"].ewm(span=50, adjust=False, min_periods=30).mean()
    r = pd.Series(0.0, index=g.index)
    r[(g["close"] > e20) & (e20 > e50)] = 1
    r[(g["close"] < e20) & (e20 < e50)] = -1
    r[e50.isna()] = np.nan
    r.index = r.index.tz_convert("UTC")
    return r


def verdichten(df: pd.DataFrame, minuten: int) -> pd.DataFrame:
    """5-Minuten-Kerzen zu längeren Grundkerzen zusammenfassen (Startzeit, nur vollständig begonnene Blöcke mit Handel)."""
    if minuten <= 5:      # Rohdaten liegen schon in dieser Länge vor
        return df
    art = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum", **({"buy": "sum"} if "buy" in df else {})}
    return df.resample(f"{minuten}min", label="left", closed="left").agg(art).dropna(subset=["open", "close"])


def kennzahlen(df: pd.DataFrame, sitzung: str, minuten: int = 5) -> pd.DataFrame:
    d = verdichten(saeubern(df), minuten)
    o, h, l, c, v = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "volume"))
    f = d[["open", "high", "low", "close", "volume"]].copy()
    tag, seit, bis = _sitzung(d.index, sitzung)
    f["tag"], f["seit"], f["bis"] = tag, seit, bis
    for n in (9, 20, 50, 200):
        f[f"ema{n}"] = ema(d["close"], n)
    f["atr"] = atr(d)
    f["rsi"] = rsi(d["close"], 14)
    linie, signal = macd(d["close"], 12, 26, 9)
    f["macd_h"] = linie - signal
    mid, sd = d["close"].rolling(20).mean(), d["close"].rolling(20).std(ddof=0)
    f["bb_o"], f["bb_u"] = mid + 2 * sd, mid - 2 * sd
    hat_volumen = bool((v > 0).mean() > 0.5)
    f["hat_volumen"] = hat_volumen
    f["minuten"] = minuten
    tagr = pd.Series(tag, index=d.index)
    typ = (d["high"] + d["low"] + d["close"]) / 3
    if hat_volumen:
        kum = d["volume"].groupby(tagr).cumsum()
        f["vwap"] = (typ * d["volume"]).groupby(tagr).cumsum() / kum.where(kum > 0)
        # relatives Volumen: gegen dieselbe Uhrzeit der letzten 10 Handelstage
        f["rvol"] = d["volume"] / _ueblich(d["volume"], seit).replace(0, np.nan)
    else:
        f["vwap"] = typ.groupby(tagr).expanding().mean().droplevel(0).sort_index()   # Durchschnittskurs ohne Volumen
        f["rvol"] = np.nan
    f["atr_rel"] = f["atr"] / _ueblich(f["atr"], seit)
    f["delta"] = (2 * d["buy"] - d["volume"]) / d["volume"].replace(0, np.nan) if "buy" in d else np.nan

    # Vortag, Eröffnungsspanne, übliche Tagesspanne
    tage = d.groupby(tag).agg(th=("high", "max"), tl=("low", "min"), tc=("close", "last"))
    vt = tage.shift().reindex(tag).set_index(d.index)
    f["vt_hoch"], f["vt_tief"], f["vt_schluss"] = vt["th"], vt["tl"], vt["tc"]
    f["spanne"] = (tage["th"] - tage["tl"]).rolling(10, min_periods=5).mean().shift().reindex(tag).to_numpy()
    f["tag_hoch"], f["tag_tief"] = d["high"].groupby(tagr).cummax(), d["low"].groupby(tagr).cummin()
    if sitzung in ("us", "xetra"):
        frueh = seit < ERSTE_MINUTEN
        for name, col, art in (("or_hoch", "high", "max"), ("or_tief", "low", "min")):
            x = d[col].where(frueh).groupby(tagr).transform(art)
            f[name] = x.where(~frueh)
    else:
        f["or_hoch"] = f["or_tief"] = np.nan
    n2 = 120 // minuten
    f["hoch24"], f["tief24"] = d["high"].rolling(n2).max().shift(), d["low"].rolling(n2).min().shift()

    # Marktstruktur aus bestätigten Hochs und Tiefs
    ph, pl = _pivots(h, l)
    f["ph"], f["ph2"] = _letzte_zwei(ph)
    f["pl"], f["pl2"] = _letzte_zwei(pl)
    f["struktur"] = np.where((f["ph"] > f["ph2"]) & (f["pl"] > f["pl2"]), 1, np.where((f["ph"] < f["ph2"]) & (f["pl"] < f["pl2"]), -1, 0))
    f = f.join(_profil(d, tag)) if hat_volumen else f.assign(poc=np.nan, vah=np.nan, val=np.nan)
    for k, x in _zonen(o, h, l, c, f["atr"].to_numpy()).items():
        f[k] = x

    # höhere Zeitebenen: gültig, sobald ihre Kerze zu Ende ist
    ende = d.index + pd.Timedelta(minutes=minuten)
    summe = np.zeros(len(d))
    for name, gewicht in ebenen(minuten).items():
        r = _ebene(d, REGEL[name], sitzung).dropna()
        x = pd.merge_asof(pd.DataFrame({"t": ende}), pd.DataFrame({"t": r.index, "r": r.to_numpy()}), on="t")["r"].to_numpy() if len(r) else np.full(len(d), np.nan)
        f[f"r_{name}"] = x
        summe += gewicht * np.nan_to_num(x)
    f["richtung"] = summe
    f["r_haupt"] = f[max(((g, "r_" + n) for n, g in ebenen(minuten).items()))[1]]
    f["r_basis"] = np.where((f["close"] > f["ema20"]) & (f["ema20"] > f["ema50"]), 1, np.where((f["close"] < f["ema20"]) & (f["ema20"] < f["ema50"]), -1, 0))
    return f


def ebenen(minuten: int) -> dict[str, int]:
    return KURZ if minuten == 1 else LANG


def marktlage(z: pd.Series) -> str:
    """bullisch, bärisch oder seitwärts – aus den Zeitebenen 15m bis 4h."""
    return "bullisch" if z["richtung"] >= 4 else "bärisch" if z["richtung"] <= -4 else "seitwärts"
