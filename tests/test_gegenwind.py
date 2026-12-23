"""Gegenwind: nur an Paniktagen, Kauf Eröffnung/Verkauf Schluss, Stop, Kosten, kein Blick in die Zukunft."""
import numpy as np
import pandas as pd
import pytest

from tradingagent.ml import gegenwind as g


def _frames(n=400, k=8, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2025-10-01", periods=n)
    out = {}
    for i in range(k):
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.008, n)))
        o = np.r_[100, c[:-1]] * np.exp(rng.normal(0, 0.002, n))
        out[f"S{i}"] = pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.004, "low": np.minimum(o, c) * 0.996, "close": c, "volume": 1e6}, index=idx)
    return out


def _panic(f, t, gaps, rets, low=None):
    for s, gap, ret in zip(f, gaps, rets):
        prev = f[s]["close"].iloc[t - 1]
        o = prev * (1 + gap)
        c = o * (1 + ret)
        f[s].iloc[t, :4] = [o, max(o, c) * 1.001, min(o, c) * 0.999 if low is None else o * (1 + low), c]
    return f


def test_ohne_panik_kein_trade_und_an_paniktagen_die_zwei_tiefsten():
    f = _frames()
    assert g.candidates(f)[0].empty
    f = _panic(f, 350, [-.02, -.022, -.024, -.03, -.035, -.02, -.021, -.023], [.02] * 8)
    found, gaps, days = g.candidates(f)
    r = g.simulate(found[found["date"] == days[350]], days, str(days[300].date()))
    assert [t["symbol"] for t in r["trades"]] == ["S4", "S3"]
    assert r["trades"][0]["ergebnis"] == pytest.approx(2500 * (0.02 - 0.002) - 16, abs=0.01)
    assert gaps["USA"].iloc[350] <= -0.015


def test_stop_und_schlechtere_kurse():
    f = _panic(_frames(), 350, [-.03] * 8, [-.01] * 8, low=-.12)
    found, _, days = g.candidates(f)
    one = found[found["date"] == days[350]]
    a = g.simulate(one, days, str(days[300].date()))
    b = g.simulate(one, days, str(days[300].date()), extra=0.004)
    assert all(t["stop"] for t in a["trades"]) and a["trades"][0]["kursgewinn"] < -0.01
    assert b["eq"].iloc[-1] < a["eq"].iloc[-1]


def test_signal_haengt_nicht_vom_rest_des_tages_oder_der_zukunft_ab():
    f = _panic(_frames(), 350, [-.03] * 8, [.01] * 8)
    day = f["S0"].index[350]
    a = g.candidates(f)[0]
    h = {s: d.iloc[:351].copy() for s, d in f.items()}
    for s in h:                                            # gleicher Start, anderer Verlauf
        h[s].iloc[350, 1:4] = [h[s].iloc[350, 0] * 1.05, h[s].iloc[350, 0] * 0.95, h[s].iloc[350, 0] * 0.97]
    b = g.candidates(h)[0]
    pd.testing.assert_frame_equal(a[a["date"] == day][["sym", "gap", "atr"]].reset_index(drop=True), b[b["date"] == day][["sym", "gap", "atr"]].reset_index(drop=True))


def test_bericht():
    r = g.run(_panic(_frames(), 350, [-.03] * 8, [.03] * 8), {"S1": "Beispiel AG"})
    assert r["rueckblick"]["trades"] >= 2 and r["vorwaerts"]["tage"] > 0 and r["marktluecke"]["USA"]["tag"]
