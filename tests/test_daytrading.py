"""AI Daytrading: Rechnungen, Regeln und der Gleichlauf von Rückblick und Live-Dienst."""
import dataclasses
import json
import time

import numpy as np
import pandas as pd
import pytest

from tradingagent.crypto_box import Box, open_sealed
from tradingagent.daytrading import config, dienst as D, kalender, rueckblick as R
from tradingagent.daytrading.analyse import _pivots, kennzahlen, saeubern, verdichten
from tradingagent.daytrading.journal import Journal, trade_aus_json, trade_zu_json
from tradingagent.daytrading.risiko import Offen, Waechter, groesse
from tradingagent.daytrading.setups import Plan, spiegeln, suchen
from tradingagent.daytrading.verlauf import Trade

CFG = config.load()
KURZ = CFG.als("kurz")
FREI = dataclasses.replace(CFG, klassen={**CFG.klassen, "krypto": {**CFG.klassen["krypto"], "kosten": 0.0}})
T0 = pd.Timestamp("2026-12-01T10:00Z")
MIN5 = pd.Timedelta(minutes=5)


def kurse(seed=1, tage=40, start="2026-10-01"):
    g = np.random.default_rng(seed)
    n = 288 * tage
    c = 100 * np.exp(np.cumsum(g.normal(0, .0012, n)))
    o = np.r_[c[0], c[:-1]]
    e = np.abs(g.normal(0, .0007, (2, n)))
    v = g.gamma(2, 50, n)
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * (1 + e[0]), "low": np.minimum(o, c) * (1 - e[1]), "close": c, "volume": v, "buy": v * g.uniform(.3, .7, n)},
                        index=pd.date_range(start, periods=n, freq="5min", tz="UTC", name="ts"))


def plan(setup="fehlausbruch", seite=1, entry=100.0, stop=99.0, ziele=(101.0, 102.0, 103.0), gueltig=3, max_kerzen=72):
    return Plan("BTC", "BTCUSDT", setup, seite, T0, entry, entry, (entry, entry), stop, list(ziele), [1 / 3] * 3, 1.8, 2.0, 80, {}, [], [], gueltig, max_kerzen)


def lauf(p, kerzen, kosten=0.0, **kw):
    t = Trade(p, kosten)
    for i, k in enumerate(kerzen):
        t.kerze(T0 + pd.Timedelta(minutes=5 * i), *k, **kw)
    return t


# ---------- Größe, Hebel, Risiko ----------
def test_positionsgroesse_von_hand_nachgerechnet():
    k = {"kosten": 0.0, "hebel_max": 10, "stueckelung": 0.01}
    g = groesse(100, 99, [101, 102], [.5, .5], k, kapital=5000, risiko_prozent=0.75, max_kapital_prozent=33)
    # 37,50 € Risiko / 1 € je Stück = 37,5 Stück = 3.750 €; dafür stehen 1.650 € bereit -> Hebel 2,3
    assert g.menge == 37.5 and g.wert_eur == 3750 and g.hebel == 2.3
    assert g.risiko_eur == pytest.approx(37.5) and g.risiko_prozent == pytest.approx(0.75)
    assert g.gewinne_eur == pytest.approx([37.5, 75]) and g.gewinn_plan_eur == pytest.approx(56.25)


def test_kosten_verkleinern_die_position_und_stehen_im_risiko():
    k = {"kosten": 0.1, "hebel_max": 10, "stueckelung": 0.01}
    g = groesse(100, 99, [102], [1], k, kapital=5000, risiko_prozent=0.75, max_kapital_prozent=33)
    assert g.menge == 31.27                                     # 37,5 / (1 + 0,1 + 0,099)
    assert g.risiko_eur == pytest.approx(31.27 * 1.199) and g.risiko_eur <= 37.5
    assert g.gewinne_eur[0] == pytest.approx(31.27 * (2 - 0.1 - 0.102))


def test_hebelgrenze_verkleinert_die_position_statt_das_risiko_zu_erhoehen():
    k = {"kosten": 0.0, "hebel_max": 2, "stueckelung": 0.01}
    g = groesse(100, 99.9, [100.2], [1], k, kapital=5000, risiko_prozent=0.75, max_kapital_prozent=33)
    assert g.hebel == 2 and g.wert_eur == 3300 and g.risiko_eur == pytest.approx(3.3)


@pytest.mark.parametrize("seite", [1, -1])
def test_risiko_nie_ueber_budget(seite):
    g0 = np.random.default_rng(0)
    for _ in range(500):
        e = float(g0.uniform(.05, 50000)); d = e * float(g0.uniform(.0005, .05)); kl = CFG.klassen[g0.choice(list(CFG.klassen))]
        g = groesse(e, e - seite * d, [e + seite * d], [1], kl, kapital=5000, risiko_prozent=.75, max_kapital_prozent=33, eur_je_einheit=.9)
        assert g.risiko_eur <= 37.5 + 1e-6 and g.hebel <= kl["hebel_max"] and g.kapital_eur <= 1650 + 1e-6


def test_short_rechnet_wie_long():
    k = {"kosten": 0.0, "hebel_max": 10, "stueckelung": 0.01}
    a = groesse(100, 99, [102], [1], k, kapital=5000, risiko_prozent=1, max_kapital_prozent=33)
    b = groesse(100, 101, [98], [1], k, kapital=5000, risiko_prozent=1, max_kapital_prozent=33)
    assert a.menge == b.menge and a.gewinne_eur == b.gewinne_eur


def test_waechter_sperrt():
    k = CFG.konto
    w = Waechter(k, 5000.0)
    n = Offen("A", 1, "future", 37.5, 3000)
    assert w.pruefen(n) == []
    w.offen = [Offen("B", 1, "future", 37.5, 3000)]
    assert w.pruefen(n, {"B": 0.9}) == ["fast dieselbe Wette wie B"]
    assert w.pruefen(n, {"B": -0.9}) == []
    assert w.pruefen(Offen("A", -1, "future", 37.5, 1), {"B": -0.9}) == ["fast dieselbe Wette wie B"]
    w.offen = [Offen(x, 1, "future", 37.5, 1) for x in "BCD"]
    assert any("offene Positionen" in x for x in w.pruefen(n)) and any("Gesamtrisiko" in x for x in w.pruefen(n))
    w.offen = []
    w.gebucht(-100.1)
    assert any("Tagesverlustlimit" in x for x in w.pruefen(n))
    w.neuer_tag("morgen")
    assert w.pruefen(n) == []
    assert any("zu hoch" in x for x in w.pruefen(Offen("A", 1, "future", 60, 1)))


# ---------- Ablauf eines Trades ----------
def test_alle_ziele():
    t = lauf(plan(), [(100, 100.5, 99.5, 100), (100, 101.2, 100, 101), (101, 103.5, 100.9, 103)])
    assert t.status == "geschlossen" and t.r == pytest.approx(2.0) and t.ziel == 3


def test_stop_und_ziel_in_einer_kerze_zaehlt_als_stop():
    t = lauf(plan(), [(100, 100.5, 99.5, 100), (100, 103.5, 98.9, 103)])
    assert t.r == pytest.approx(-1) and t.grund == "Stop-Loss erreicht"


def test_luecke_unter_den_stop_kostet_mehr_als_1r():
    t = lauf(plan(), [(100, 100.5, 99.5, 100), (98, 98.5, 97.5, 98)])
    assert t.r == pytest.approx(-2)


def test_nach_ziel_1_ist_der_rest_abgesichert():
    t = lauf(plan(), [(100, 100.5, 99.5, 100), (100, 101.2, 100.1, 101), (101, 101, 99, 99.2)])
    assert t.r == pytest.approx(1 / 3) and t.stop == 100


def test_stop_wandert_nie_zurueck_und_kosten_zaehlen_doppelt():
    t = lauf(plan(), [(100, 100.5, 99.5, 100), (100, 103.5, 100, 103)], kosten=0.001)
    assert t.r_brutto == pytest.approx(2) and t.r == pytest.approx(2 - 0.001 * (100 + 102))


def test_stop_order_und_limit_order():
    k = [(99.5, 99.8, 99.4, 99.7), (99.7, 100.3, 99.6, 100.2)]
    assert lauf(plan("ruecksetzer"), k).einstieg == 100
    assert lauf(plan("ruecksetzer"), [(99.5, 99.8, 99.4, 99.7)] * 3).status == "verfallen"
    assert lauf(plan("ruecksetzer"), [(99.5, 99.6, 98.9, 99)]).grund.startswith("Stop vor dem Einstieg")
    assert lauf(plan("ausbruch"), [(100.5, 100.6, 100.3, 100.4), (100.4, 100.5, 99.9, 100.1)]).einstieg == 100
    assert lauf(plan("ausbruch"), [(100.5, 101.1, 100.3, 101)]).grund.startswith("Kursziel 1 ohne Einstieg")


def test_short_ist_das_spiegelbild():
    k = [(100, 100.5, 99.5, 100), (100, 101.2, 100, 101), (101, 103.5, 100.9, 103)]
    s = [(-o, -l, -h, -c) for o, h, l, c in k]
    t = lauf(plan(seite=-1, entry=-100., stop=-99., ziele=(-101., -102., -103.)), s)
    assert t.r == pytest.approx(2)


def test_richtungswechsel_und_zeitablauf():
    assert lauf(plan(), [(100, 100.5, 99.5, 100), (100, 100.5, 99.8, 100.2)], richtung=-4).grund.startswith("Marktrichtung")
    assert lauf(plan(max_kerzen=2), [(100, 100.5, 99.5, 100)] * 4).grund == "Haltedauer abgelaufen"


def test_trade_ueberlebt_neustart():
    t = lauf(plan(), [(100, 100.5, 99.5, 100), (100, 101.2, 100.1, 101)])
    assert trade_aus_json(*trade_zu_json(t)) == t


# ---------- Analyse ----------
@pytest.mark.parametrize("sitzung", ["crypto", "futures"])
def test_kein_blick_in_die_zukunft(sitzung):
    d = kurse(tage=25)
    voll = kennzahlen(d, sitzung, 15)
    for n in (5000, 6000, 7000):
        n -= n % 3
        teil = kennzahlen(d.iloc[:n], sitzung, 15)
        z = teil.index[-1]
        pd.testing.assert_series_equal(teil.loc[z], voll.loc[z], check_exact=False, rtol=1e-9)


def test_hoehere_zeitebene_gilt_erst_ab_kerzenende():
    d = kurse(tage=20)
    f = kennzahlen(d, "crypto", 15)
    x = f["r_4h"].dropna()
    wechsel = x.index[x.diff().fillna(0) != 0] + pd.Timedelta(minutes=15)
    assert len(wechsel) > 3 and all(t.hour % 4 == 0 and t.minute == 0 for t in wechsel)


def test_fehlkurse_fliegen_raus():
    d = kurse(tage=2)
    d.iloc[100, :4] = 0
    d.iloc[200, :4] *= 100
    s = saeubern(d)
    assert len(s) == len(d) - 2 and s["high"].max() < 150


def test_pivot_erst_nach_bestaetigung():
    h = np.array([1, 2, 3, 9, 3, 2, 1, 1, 1.]); ph, _ = _pivots(h, h)
    assert ph[6] == 9 and np.isnan(ph[:6]).all()


def test_spiegeln_ist_umkehrbar():
    f = kennzahlen(kurse(tage=5), "crypto", 15)
    pd.testing.assert_frame_equal(spiegeln(spiegeln(f)), f)


def test_spiegelmarkt_gibt_gespiegelte_signale():
    d = kurse(3, 30)
    e = d.copy()
    e["open"], e["high"], e["low"], e["close"] = 200 - d["open"], 200 - d["low"], 200 - d["high"], 200 - d["close"]
    e["buy"] = d["volume"] - d["buy"]
    w = CFG.werte["BTC"]
    a, _ = suchen(kennzahlen(d, "crypto", 15), w, FREI, alle=True)
    b, _ = suchen(kennzahlen(e, "crypto", 15), w, FREI, alle=True)
    s = lambda x, v: {(i, p.setup, v * p.seite) for i, p in x}
    assert len(a) > 20 and len(s(a, 1) & s(b, -1)) / len(s(a, 1) | s(b, -1)) > 0.97


def test_plaene_sind_in_sich_stimmig():
    d = kurse(5, 40)
    for _, p in suchen(kennzahlen(d, "crypto", 15), CFG.werte["BTC"], FREI)[0]:
        s = p.seite
        assert s * (p.entry - p.stop) > 0 and p.zone[0] <= p.zone[1]
        assert s * (p.ziele[0] - p.entry) == pytest.approx(p.risiko) and s * (p.ziele[1] - p.entry) == pytest.approx(2 * p.risiko)
        assert all(s * (b - a) > 0 for a, b in zip(p.ziele, p.ziele[1:])) and sum(p.anteile) == pytest.approx(1)
        assert p.score == sum(p.teile.values()) and CFG.plan["min_score"] <= p.score <= 100 and p.crv >= CFG.plan["min_crv"]


def test_ohne_volumen_kein_ausbruch_und_keine_punkte():
    d = kurse(5, 40).drop(columns="buy")
    d["volume"] = 0.0
    p = [x for _, x in suchen(kennzahlen(d, "crypto", 15), CFG.werte["BTC"], FREI, alle=True)[0]]
    assert p and all(x.setup != "ausbruch" and x.teile["volumen"] == 0 for x in p)


def test_zufallskurse_ergeben_ohne_kosten_keinen_gewinn():
    x = R.einzeln({v: kurse(s, 60) for v, s in (("BTC", 11), ("ETH", 12), ("SOL", 13), ("XRP", 14), ("BNB", 15), ("ADA", 16))}, FREI, 15, zufall=0)
    k = R.kennwerte(x[x["status"] == "geschlossen"])
    assert k["trades"] > 400 and abs(k["erwartung_r"]) < 0.1 and abs(k["t_wert"]) < 2.5
    assert not any(f["freigegeben"] for f in R.freigabe(x, FREI))


# ---------- Kalender ----------
def test_kalender():
    k = kalender.Kalender()
    k.termine = kalender.lesen([{"title": "CPI m/m", "country": "USD", "date": "2026-12-01T08:30:00-05:00", "impact": "High"}, {"title": "x", "country": "USD", "date": "2026-12-01T08:00:00-05:00", "impact": "Low"},
                                {"title": "Main Refinancing Rate", "country": "EUR", "date": "2026-12-01T12:00:00+00:00", "impact": "High"}, {"title": "kaputt", "country": "USD", "impact": "High"}])
    assert [t["name"] for t in k.termine] == ["Zinsentscheid der EZB", "Verbraucherpreise (Monat)"]
    assert k.minuten_bis(pd.Timestamp("2026-12-01T11:00Z"), "EUR") == 60 and k.minuten_bis(pd.Timestamp("2026-12-01T11:00Z"), "USD") == 150
    assert k.minuten_bis(pd.Timestamp("2026-12-01T13:45Z"), "USD") == 0 and k.minuten_bis(pd.Timestamp("2026-12-01T15:00Z"), "USD") is None


# ---------- Live-Dienst ----------
class Strom:
    kurs: dict = {}

    def __init__(self): self.x = []
    def abholen(self):
        x, self.x = self.x, []
        return x


def _dienst(tmp_path, monkeypatch, werte=("BTC",), cfg=FREI, **kw):
    cfg = dataclasses.replace(cfg, werte={v: cfg.werte[v] for v in werte})
    monkeypatch.setattr(D.quellen, "yahoo", lambda *a, **k: {})
    monkeypatch.setattr(D.quellen, "binance", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("aus")))
    monkeypatch.setattr(kalender.Kalender, "aktualisieren", lambda self: None)
    d = D.Dienst(cfg, Journal(tmp_path / "dt.sqlite"), site=tmp_path, strom=Strom(), kalender=kalender.Kalender(), test_datei=tmp_path / "fehlt.json", senden=lambda *a, **k: True, **kw)
    d.eur["USD"] = 1.0
    d._quartalszahlen = lambda jetzt: set()
    return d


@pytest.mark.parametrize("modus,tage,ab_tag,mind", [("lang", 20, 16, 4), ("kurz", 9.2, 8.95, 3)])
def test_live_dienst_macht_dieselben_trades_wie_der_rueckblick(tmp_path, monkeypatch, modus, tage, ab_tag, mind):
    cfg = FREI.als(modus)
    m, k = cfg.plan["verlauf_minuten"], cfg.plan["kerze_minuten"]
    schritt, puffer = pd.Timedelta(minutes=m), pd.Timedelta(seconds=5)
    d = kurse(21, int(np.ceil(tage)) * 5 // m if m == 1 else tage)
    if m == 1:
        d = d.iloc[:int(1440 * tage)]
        d.index = pd.date_range("2026-10-01", periods=len(d), freq="1min", tz="UTC", name="ts")
    x = R.einzeln({"BTC": d}, cfg, k, alle=False, zufall=0)
    ab = d.index[int(1440 // m * ab_tag)]
    monkeypatch.setattr(D.Dienst, "ausgabe", lambda self, jetzt: {})

    def neu(alt=None):
        n = _dienst(tmp_path, monkeypatch, cfg=cfg)
        n.w.pruefen = lambda *a, **k: ["belegt"] if n.lauf else []     # ein Trade je Wert wie im Rückblick, sonst keine Kontogrenzen
        if alt:
            n.kurse, n.f, n.strom = alt.kurse, alt.f, alt.strom
        return n
    dienst = neu()
    dienst.kurse["BTC"] = d[d.index < ab]
    dienst.rechnen({"BTC"})
    for n, t in enumerate(d.index[d.index >= ab]):
        jetzt = t + schritt + puffer
        dienst.strom.x = [("BTC", d.loc[[t]])]
        if n == 100:                               # Neustart mitten im Betrieb
            dienst = neu(dienst)
        dienst.runde(jetzt)
    live = {t["zeit"]: (t["status"], round(t["r"], 9)) for t in dienst.j.fertige()}
    r = x[(x["zeit"] > ab + pd.Timedelta(minutes=5 if m == 1 else 720)) & x["status"].isin(["geschlossen", "verfallen"])]
    soll = {z.isoformat(): (s, round(t, 9) if s == "geschlossen" else 0) for z, s, t in zip(r["zeit"], r["status"], r["r"])}
    gleich = {k for k in soll if live.get(k) == soll[k]}
    assert len(soll) >= mind and len(gleich) >= len(soll) - 1, (soll, live)


def test_kurze_trades_sind_nach_hoechstens_5_minuten_zu():
    d = kurse(4, 45)
    d.index = pd.date_range("2026-10-01", periods=len(d), freq="1min", tz="UTC", name="ts")
    x = R.einzeln({"BTC": d}, KURZ, 1, alle=False, zufall=0)
    z = x[x["status"] == "geschlossen"]
    assert len(z) > 20 and set(z["seite"]) == {1, -1}
    for t in z["trade"]:
        assert t.einstieg_zeit >= t.plan.zeit + pd.Timedelta(minutes=1)             # erst nach der Reaktionszeit
        assert t.ende_zeit - t.einstieg_zeit <= pd.Timedelta(minutes=5)


def test_kurz_nur_maerkte_ohne_grosse_verzoegerung():
    assert all(w.verzoegerung == 0 for w in KURZ.werte.values()) and KURZ.plan["max_minuten"] == 5


def test_ausgabe_verschluesselt_und_ohne_signal_kein_trade(tmp_path, monkeypatch):
    d = _dienst(tmp_path, monkeypatch, box=Box("testpasswort-123"))
    d.kurse["BTC"] = kurse(2, 20)
    jetzt = d.kurse["BTC"].index[-1] + pd.Timedelta(minutes=6)
    d.rechnen({"BTC"})
    d.runde(jetzt)
    doc = json.loads((tmp_path / "daytrading_lang.json").read_text())
    a = open_sealed("testpasswort-123", d.box.kdf_header(), doc)
    assert a["kein_trade"] == D.KEIN_TRADE and a["signale"] == [] and a["maerkte"][0]["art"] == "verzögert"
    k = open_sealed("testpasswort-123", d.box.kdf_header(), json.loads((tmp_path / "dt" / "lang_BTC.json").read_text()))
    assert len(k["kerzen"]) == 160 and len(k["kerzen"][0]) == len(k["spalten"])


def test_nicht_freigegebenes_setup_ist_nur_probe(tmp_path, monkeypatch):
    d = _dienst(tmp_path, monkeypatch)
    d.kurse["BTC"] = kurse(2, 20)
    d.rechnen({"BTC"})
    p = dataclasses.replace(plan(), zeit=d.kurse["BTC"].index[-1] + MIN5)
    d._annehmen(p, p.zeit)
    a = d.ausgabe(p.zeit)
    assert a["signale"] == [] and len(a["proben"]) == 1 and a["kein_trade"]
    d.frei = {("krypto", "fehlausbruch")}
    d.lauf.clear(); d.w.offen.clear()
    d._annehmen(p, p.zeit)
    a = d.ausgabe(p.zeit)
    assert len(a["signale"]) == 1 and a["kein_trade"] is None
    json.dumps(a)


def test_veraltete_kerzen_geben_kein_signal(tmp_path, monkeypatch):
    d = _dienst(tmp_path, monkeypatch)
    d.kurse["BTC"] = kurse(2, 20)
    d.rechnen({"BTC"})
    monkeypatch.setattr(D, "suchen", lambda *a, **k: pytest.fail("darf nicht suchen"))
    assert d.suche({"BTC"}, d.kurse["BTC"].index[-1] + pd.Timedelta(hours=1)) == []
    assert d.kurs("BTC", d.kurse["BTC"].index[-1] + pd.Timedelta(hours=1))["art"] == "letzter Stand"


def test_verkuerzter_handelstag_nie_ueber_nacht(tmp_path, monkeypatch):
    d = _dienst(tmp_path, monkeypatch, werte=("AAPL",))
    i = pd.DatetimeIndex(["2026-12-24T17:50Z", "2026-12-24T17:55Z", "2026-12-28T14:30Z"], name="ts")
    d.kurse["AAPL"] = pd.DataFrame({"open": [100., 100, 101], "high": [100.2, 100.2, 101], "low": [99.9, 99.9, 101], "close": [100., 100, 101], "volume": 1.}, index=i)
    p = dataclasses.replace(plan(), id="AAPL", symbol="AAPL", zeit=i[0])
    t = Trade(p, 0.0)
    g = {"risiko_eur": 1, "wert_eur": 1, "menge": 1, "eur_je_einheit": 1}
    d.lauf[d.j.neu(t, True, "x", g, {"lage": "seitwärts"})] = (t, {"groesse": g, "umfeld": {"lage": "seitwärts"}, "probe": True, "version": "x"})
    d.ueberwachen({"AAPL"})
    assert t.grund == "Handelsschluss" and not d.lauf and d.ausgabe(i[-1])["leistung"]["trades"] == 1


def test_binance_strom_liest_kerzen():
    s = D.BinanceStrom({"BTC": "BTCUSDT"})
    k = {"t": 1797984600000, "s": "BTCUSDT", "o": "1", "h": "2", "l": "0.5", "c": "1.5", "v": "10", "V": "6", "x": False}
    s.verarbeiten(json.dumps({"data": {"k": k}})); assert s.abholen() == [] and s.kurs["BTC"][0] == 1.5
    s.verarbeiten(json.dumps({"data": {"k": {**k, "x": True}}}))
    (v, d), = s.abholen()
    assert v == "BTC" and d["buy"].iloc[0] == 6 and d.index[0] == pd.Timestamp("2026-12-22T23:30Z") + pd.Timedelta(minutes=(1797984600 - pd.Timestamp("2026-12-22T23:30Z").timestamp()) // 60)


def test_noetige_trefferquote():
    i = pd.date_range("2026-10-01", periods=5000, freq="1min", tz="UTC")
    c = pd.Series(100 * np.exp(0.001 * (np.arange(5000) % 2)), index=i)         # springt jede Minute um 0,1 %
    b = R.bewegung(c, [60, 120])
    assert b[60] == pytest.approx(0.001) and 120 not in b
    z = {k["klasse"]: k for k in R.zeitfenster({"ES": pd.DataFrame({"close": c})}, {}, CFG)}["future"]
    assert z["fenster"][0]["noetig"] == pytest.approx(0.5 + 0.0003 / 0.002)


def test_bericht_laeuft_durch():
    d = kurse(4, 30)
    e = d.copy(); e.index = pd.date_range("2026-10-01", periods=len(d), freq="1min", tz="UTC", name="ts")
    r = R._rund({"stand": "2026-12-23", "zeitfenster": R.zeitfenster({"BTC": e}, {}, CFG), "kurz": R.auswerten({"BTC": e}, KURZ, {"USD": .9, "EUR": 1}), "lang": R.auswerten({"BTC": d}, CFG.als("lang"), {"USD": .9, "EUR": 1})})
    json.dumps(r); t = R.bericht(r)
    assert "nur Probe" in t and "| 5 Min |" in t
