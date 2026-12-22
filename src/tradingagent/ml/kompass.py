"""„Kompass“ – eigene, langsame ETF-Strategie (Phase 6). Die Regeln sind seit 23.12.2026 eingefroren.

Zehn Zeiträume (3 bis 12 Monate) stimmen je ETF ab, ob er gestiegen ist. Einmal je Woche:
  Kauf     ab 80 % Zustimmung, stärkste zuerst (Rendite je Schwankung), höchstens 3 ETFs zu je einem Drittel
  Verkauf  erst bei höchstens 20 % Zustimmung oder 25 % unter dem Höchstkurs seit Kauf
Der weite Abstand zwischen Kauf und Verkauf ist die „Kostenbremse“: rund 2 bis 4 Order im Jahr.
Ausgewählt wurden die Regeln nur an 2005–2014 (US-ETFs), geprüft einmalig an 2015–2026 – siehe docs/KOMPASS.md.
Kein Bestandteil der freigegebenen Phase-4-Regeln: deren enger Stop und Kill Switch passen nicht dazu.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

ETFS = {"EXXT.DE": "Nasdaq-100", "SXR8.DE": "S&P 500", "EXSA.DE": "Stoxx Europe 600",
        "IS3N.DE": "Schwellenländer", "4GLD.DE": "Gold", "EUNH.DE": "Euro-Staatsanleihen"}
BENCH = "EUNL.DE"
HORIZONS = tuple(range(63, 253, 21))
SLOTS, ENTRY, EXIT, EMERGENCY = 3, 0.8, 0.2, 0.25
CAPITAL, FEE, HALF_SPREAD, SLIP = 5000.0, 8.0, 0.0005, 0.0005
TEST_START, FORWARD_START = "2015-01-02", "2026-12-23"


def buy_price(p: float) -> float:
    return p * (1 + HALF_SPREAD) * (1 + SLIP)


def sell_price(p: float) -> float:
    return p * (1 - HALF_SPREAD) * (1 - SLIP)


def signals(frames: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    syms = [s for s in ETFS if s in frames]
    close = pd.DataFrame({s: frames[s]["close"] for s in syms}).sort_index()
    opens = pd.DataFrame({s: frames[s]["open"] for s in syms}).reindex(close.index)
    close = close.ffill(limit=10)
    votes = sum((close > close.shift(h)).astype(float) for h in HORIZONS) / len(HORIZONS)
    votes = votes.where(close.shift(252).notna())
    vol = close.pct_change(fill_method=None).rolling(63, min_periods=40).std() * math.sqrt(252)
    power = sum(close / close.shift(h) - 1 for h in HORIZONS) / len(HORIZONS) / vol
    return opens, close, votes, power


def simulate(sig: tuple, start: str, end: Any = None) -> dict[str, Any]:
    opens, close, votes, power = sig
    d = close.index
    s = d.searchsorted(pd.Timestamp(start))
    e = d.searchsorted(pd.Timestamp(end), side="right") if end is not None else len(d)
    O, C, V, P = (x.to_numpy() for x in (opens, close, votes, power))
    week = d.isocalendar().week.to_numpy()
    cash, fees, pos, eq, trades, orders = CAPITAL, 0.0, {}, [], [], []
    pending: tuple[set[int], list[int]] | None = None
    for t in range(s, e):
        if pending:
            for j in pending[0]:
                if j in pos and not np.isnan(O[t, j]):
                    q = pos.pop(j)
                    amount = q["qty"] * sell_price(O[t, j]) - FEE
                    cash, fees = cash + amount, fees + FEE
                    trades.append(amount - q["cost"])
                    orders.append({"tag": str(d[t].date()), "art": "Verkauf", "etf": ETFS[close.columns[j]], "ergebnis": round(trades[-1], 2)})
            for j in pending[1]:
                if j in pos or len(pos) >= SLOTS or np.isnan(O[t, j]):
                    continue
                equity = cash + sum(q["qty"] * C[t - 1, k] for k, q in pos.items())
                qty = math.floor(min(equity / SLOTS, cash - FEE) / buy_price(O[t, j]))
                if qty <= 0 or FEE > 0.01 * qty * O[t, j]:
                    continue
                cost = qty * buy_price(O[t, j]) + FEE
                cash, fees = cash - cost, fees + FEE
                pos[j] = {"qty": qty, "cost": cost, "hi": O[t, j], "seit": str(d[t].date())}
                orders.append({"tag": str(d[t].date()), "art": "Kauf", "etf": ETFS[close.columns[j]], "betrag": round(cost, 2)})
            pending = None
        for j, q in pos.items():
            q["hi"] = max(q["hi"], C[t, j])
        eq.append(cash + sum(q["qty"] * C[t, j] for j, q in pos.items()))
        if t + 1 < len(d) and week[t + 1] != week[t]:   # Wochenschluss: entscheiden, ausführen zur nächsten Eröffnung
            sells = {j for j, q in pos.items() if V[t, j] <= EXIT or C[t, j] < q["hi"] * (1 - EMERGENCY)}
            cand = sorted((j for j in range(C.shape[1]) if j not in pos and V[t, j] >= ENTRY), key=lambda j: -P[t, j])
            buys = cand[:SLOTS - len(pos) + len(sells)]
            if sells or buys:
                pending = (sells, buys)
    return {"eq": pd.Series(eq, index=d[s:e], dtype=float), "trades": trades, "fees": fees, "orders": orders,
            "pos": [{"etf": ETFS[close.columns[j]], "seit": q["seit"], "wert": round(q["qty"] * C[e - 1, j], 2),
                     "ergebnis": round(q["qty"] * C[e - 1, j] - q["cost"], 2)} for j, q in pos.items()]}


def hold(df: pd.DataFrame, start: str) -> pd.Series:
    x = df.loc[start:].dropna(subset=["open", "close"])
    if x.empty:
        return pd.Series(dtype=float)
    px = buy_price(x["open"].iloc[0])
    qty = math.floor((CAPITAL - FEE) / px)
    return CAPITAL - FEE - qty * px + qty * x["close"]


def metrics(eq: pd.Series) -> dict[str, Any]:
    if len(eq) < 2:
        return {}
    years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1 / 365.25)
    r = eq.pct_change().dropna()
    path = pd.concat([pd.Series([CAPITAL]), eq])
    return {"ende": eq.iloc[-1], "rendite": eq.iloc[-1] / CAPITAL - 1, "cagr": (eq.iloc[-1] / CAPITAL) ** (1 / years) - 1,
            "max_rueckgang": (path / path.cummax() - 1).min(), "sharpe": r.mean() / r.std() * math.sqrt(252) if r.std() > 0 else None}


def yearly(eq: pd.Series) -> dict[int, float]:
    last = eq.groupby(eq.index.year).last()
    return (last / last.shift(1).fillna(CAPITAL) - 1).to_dict()


def run(frames: dict[str, pd.DataFrame]) -> dict[str, Any]:
    sig = signals(frames)
    test, bench = simulate(sig, TEST_START), hold(frames[BENCH], TEST_START)
    fwd, fwd_bench = simulate(sig, FORWARD_START), hold(frames[BENCH], FORWARD_START)
    ky, by = yearly(test["eq"]), yearly(bench)
    weekly = lambda s: [[int(t.timestamp()), round(float(v) / CAPITAL, 4)] for t, v in s.resample("W-FRI").last().dropna().items()]  # noqa: E731
    votes = sig[2].iloc[-1]
    return {
        "erstellt": datetime.now(timezone.utc).isoformat(timespec="minutes"), "stand_kurse": str(sig[1].index[-1].date()),
        "startkapital": CAPITAL, "pruefzeitraum_ab": TEST_START,
        "rueckblick": {**metrics(test["eq"]), "trades": len(test["trades"]), "order": len(test["orders"]), "gebuehren": test["fees"],
                       "trefferquote": float(np.mean([x > 0 for x in test["trades"]])) if test["trades"] else None},
        "msci_world": metrics(bench),
        "jahre": [{"jahr": y, "kompass": v, "msci_world": by.get(y)} for y, v in ky.items()],
        "verlauf": {"kompass": weekly(test["eq"]), "msci_world": weekly(bench)},
        "stimmen": [{"etf": ETFS[s], "zustimmung": None if pd.isna(v) else float(v)} for s, v in votes.items()],
        "vorwaerts": {"ab": FORWARD_START, "tage": len(fwd["eq"]), **metrics(fwd["eq"]), "positionen": fwd["pos"], "order": fwd["orders"],
                      "msci_world": metrics(fwd_bench)},
    }
