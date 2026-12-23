"""„Gegenwind“ – eigene Daytrading-Regel (Phase 6). Seit 23.12.2026 eingefroren, siehe docs/GEGENWIND.md.

Nur an Paniktagen: Eröffnet der mittlere Wert eines Marktes (USA bzw. Europa) mindestens 1,5 % tiefer, werden die
zwei Aktien mit dem tiefsten Start gekauft, deren Lücke 1,5 bis 4 übliche Tagesspannen (ATR) groß ist.
Verkauft wird am selben Abend, vorher nur am Stop drei Tagesspannen unter dem Kauf. Über Nacht bleibt nichts liegen.
Kostenbremse: Die Lücke muss größer sein als die Kosten der Order.
Tageskerzen reichen: Kauf = Eröffnung, Verkauf = Schluss, jeweils mit 0,1 % Abschlag und 8 € Gebühr.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

MARKET_GAP, MIN_ATR, MAX_ATR, SLOTS, STOP_ATR = -0.015, 1.5, 4.0, 2, 3.0
CAPITAL, FEE, SIDE, MIN_TURNOVER = 5000.0, 8.0, 0.001, 2e6
TEST_START, FORWARD_START = "2015-01-01", "2026-12-23"


def region(sym: str) -> str:
    return "Europa" if "." in sym else "USA"


def candidates(frames: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict[str, pd.Series], pd.DatetimeIndex]:
    """Alle Signale (eine Zeile je Wert und Tag), die Marktlücken und der Handelskalender. Kurse in Handelswährung."""
    found, gaps, days = [], {}, pd.DatetimeIndex([])
    for reg in ("USA", "Europa"):
        syms = [s for s in frames if region(s) == reg]
        if not syms:
            continue
        o, h, lo, c, v = (pd.DataFrame({s: frames[s][k] for s in syms}).sort_index() for k in ("open", "high", "low", "close", "volume"))
        ok = (o > 0) & (v > 0) & (h >= c * 0.999) & (lo <= c * 1.001) & (h >= o * 0.999) & (lo <= o * 1.001)
        o, h, lo, c, v = (x.where(ok) for x in (o, h, lo, c, v))
        full = ok.mean(axis=1) > 0.3                       # Feiertage und unvollständige Tage auslassen
        o, h, lo, c, v = (x[full] for x in (o, h, lo, c, v))
        prev = c.shift(1)
        span = np.maximum(h - lo, np.maximum((h - prev).abs(), (lo - prev).abs()))
        atr = span.ewm(alpha=1 / 14, min_periods=14).mean().shift(1) / prev   # nur bis zum Vortag
        gap = o / prev - 1
        market = gap.median(axis=1)
        turnover = (c * v).rolling(20).median().shift(1)
        size = gap / atr
        hit = (size <= -MIN_ATR) & (size > -MAX_ATR) & (gap > -0.35) & (atr > 0.003) & (atr <= 0.15) & (turnover > MIN_TURNOVER) \
            & (c.notna().cumsum().shift(1) >= 120) & c.notna()
        hit = hit.where(market <= MARKET_GAP, False).astype(bool)
        gaps[reg] = market
        days = days.union(o.index)
        for d, s in hit.stack()[lambda x: x].index:
            found.append({"date": d, "sym": s, "gap": gap.at[d, s], "atr": atr.at[d, s], "ret": c.at[d, s] / o.at[d, s] - 1,
                          "low": lo.at[d, s] / o.at[d, s] - 1})
    cols = ["date", "sym", "gap", "atr", "ret", "low"]
    return pd.DataFrame(found, columns=cols), gaps, days


def simulate(found: pd.DataFrame, days: pd.DatetimeIndex, start: str, *, extra: float = 0.0) -> dict[str, Any]:
    """extra: zusätzlicher Abschlag je Seite (schlechtere Kurse als in der Tageskerze)."""
    cal = days[days >= pd.Timestamp(start)]
    by_day = dict(tuple(found[found["date"] >= pd.Timestamp(start)].groupby("date")))
    equity, curve, trades, fees = CAPITAL, [], [], 0.0
    for d in cal:
        amount = equity / SLOTS
        if d in by_day and amount > 4 * FEE:
            pick = by_day[d].sort_values("gap")
            pick = pick[-pick["gap"] > 2 * FEE / amount + 2 * SIDE].head(SLOTS)
            for t in pick.itertuples(index=False):
                stopped = t.low <= -STOP_ATR * t.atr
                gross = -STOP_ATR * t.atr - 0.002 if stopped else t.ret
                pnl = amount * (gross - 2 * (SIDE + extra)) - 2 * FEE
                equity += pnl
                fees += 2 * FEE
                trades.append({"tag": str(d.date()), "symbol": t.sym, "luecke": t.gap, "kursgewinn": gross, "ergebnis": round(pnl, 2), "stop": bool(stopped)})
        curve.append(equity)
    return {"eq": pd.Series(curve, index=cal, dtype=float), "trades": trades, "fees": fees}


def metrics(r: dict[str, Any]) -> dict[str, Any]:
    eq, res = r["eq"], [t["ergebnis"] for t in r["trades"]]
    if len(eq) < 2:
        return {"trades": len(res)}
    years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1 / 365.25)
    path = pd.concat([pd.Series([CAPITAL]), eq])
    day = path.pct_change().dropna()
    loss = -sum(x for x in res if x <= 0)
    return {"ende": eq.iloc[-1], "rendite": eq.iloc[-1] / CAPITAL - 1, "cagr": (max(eq.iloc[-1], 1) / CAPITAL) ** (1 / years) - 1,
            "max_rueckgang": (path / path.cummax() - 1).min(), "sharpe": day.mean() / day.std() * math.sqrt(252) if day.std() > 0 else None,
            "trades": len(res), "handelstage": len({t["tag"] for t in r["trades"]}), "trefferquote": float(np.mean([x > 0 for x in res])) if res else None,
            "profit_factor": sum(x for x in res if x > 0) / loss if loss else None, "gebuehren": r["fees"]}


def run(frames: dict[str, pd.DataFrame], names: dict[str, str] | None = None) -> dict[str, Any]:
    names = names or {}
    found, gaps, days = candidates(frames)
    past, fwd = simulate(found, days, TEST_START), simulate(found, days, FORWARD_START)
    label = lambda ts: [{**t, "name": names.get(t["symbol"], t["symbol"])} for t in ts]  # noqa: E731
    yearly = pd.Series([t["ergebnis"] for t in past["trades"]], index=[int(t["tag"][:4]) for t in past["trades"]], dtype=float)
    weekly = past["eq"].resample("W-FRI").last().dropna()
    return {
        "erstellt": datetime.now(timezone.utc).isoformat(timespec="minutes"), "stand_kurse": str(days[-1].date()) if len(days) else None,
        "startkapital": CAPITAL, "ab": TEST_START,
        "rueckblick": metrics(past), "schlechtere_kurse": metrics(simulate(found, days, TEST_START, extra=0.004)),
        "jahre": [{"jahr": y, "ergebnis": float(yearly[yearly.index == y].sum()), "trades": int((yearly.index == y).sum())}
                  for y in range(int(TEST_START[:4]), (days[-1].year if len(days) else int(TEST_START[:4])) + 1)],
        "verlauf": [[int(t.timestamp()), round(v / CAPITAL, 4)] for t, v in weekly.items()],
        "letzte_trades": label(past["trades"][-12:])[::-1],
        "marktluecke": {k: {"tag": str(s.dropna().index[-1].date()), "wert": float(s.dropna().iloc[-1])} for k, s in gaps.items() if s.notna().any()},
        "schwelle": MARKET_GAP,
        "vorwaerts": {"ab": FORWARD_START, "tage": len(fwd["eq"]), **metrics(fwd), "liste": label(fwd["trades"])[::-1]},
    }
