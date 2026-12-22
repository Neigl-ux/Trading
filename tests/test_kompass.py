"""Kompass: kein Blick in die Zukunft, Kosten, höchstens drei Positionen, Vorwärtskonto."""
import numpy as np
import pandas as pd
import pytest

from tradingagent.ml import kompass as k


def _frames(end="2026-12-31", drift=0.0004):
    rng = np.random.default_rng(5)
    idx = pd.bdate_range("2013-01-01", end)
    out = {}
    for s in [*k.ETFS, k.BENCH]:
        c = 50 * np.exp(np.cumsum(rng.normal(drift, 0.01, len(idx))))
        o = c * np.exp(rng.normal(0, 0.003, len(idx)))
        out[s] = pd.DataFrame({"open": o, "close": c}, index=idx)
    return out


def test_kein_blick_in_die_zukunft():
    f = _frames()
    full = k.simulate(k.signals(f), k.TEST_START)
    cut = pd.Timestamp("2020-06-30")
    part = k.simulate(k.signals({s: d.loc[:cut] for s, d in f.items()}), k.TEST_START)
    pd.testing.assert_series_equal(part["eq"], full["eq"].loc[:cut])
    assert part["orders"] == [o for o in full["orders"] if o["tag"] <= str(cut.date())]


def test_kosten_und_hoechstens_drei_positionen():
    f = _frames()
    r = k.simulate(k.signals(f), k.TEST_START)
    n = 0
    for o in r["orders"]:
        n += 1 if o["art"] == "Kauf" else -1
        assert 0 <= n <= k.SLOTS
    assert r["fees"] == 8 * len(r["orders"]) and len(r["pos"]) == n
    first = r["orders"][0]
    sym = next(s for s, name in k.ETFS.items() if name == first["etf"])
    raw = f[sym].loc[first["tag"], "open"]
    qty = round((first["betrag"] - 8) / k.buy_price(raw))
    assert first["betrag"] == pytest.approx(qty * k.buy_price(raw) + 8, abs=0.01)


def test_bericht_mit_und_ohne_vorwaertstage():
    r = k.run(_frames())
    assert r["vorwaerts"]["tage"] > 0 and len(r["jahre"]) == 12 and len(r["stimmen"]) == 6
    assert k.run(_frames(end="2026-12-17"))["vorwaerts"]["tage"] == 0
