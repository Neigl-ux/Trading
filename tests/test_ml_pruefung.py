"""Unabhängige Prüfung Phase 6: je gefundenem Fehler ein Test (schlug vor der Korrektur fehl)."""
import json
import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from tradingagent import strategy_test as st
from tradingagent.ml import earnings as ea
from tradingagent.ml import evaluate as ev
from tradingagent.ml import features as fe
from tradingagent.ml import load_config
from tradingagent.ml import service as sv
from tradingagent.ml.registry import Registry

BENCH = "EUNL.DE"


def _frame(seed, start="2018-06-01", end="2026-12-30", sd=0.02):
    idx = pd.bdate_range(start, end)
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, sd, len(idx))))
    o = c * np.exp(rng.normal(0, 0.004, len(idx)))
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.006, "low": np.minimum(o, c) * 0.994, "close": c,
                         "volume": rng.uniform(1e5, 1e6, len(idx))}, index=idx)


def _inputs(end="2026-12-30", start="2018-06-01", n=4):
    frames = {f"S{k}": _frame(k, start, end) for k in range(n)}
    frames[BENCH] = _frame(99, start, end, sd=0.01)
    meta = {s: {"kind": "etf" if s == BENCH else "aktie", "name": s, "id": s, "usd": False} for s in frames}
    return meta, frames, None, {}


@pytest.fixture
def env(tmp_path, monkeypatch):
    (tmp_path / "site" / "data").mkdir(parents=True)
    monkeypatch.setenv("TA_MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("TA_QUOTES_FILE", str(tmp_path / "q.json"))
    monkeypatch.setenv("TA_EXPORT_DIR", str(tmp_path / "site" / "data"))
    return tmp_path


# ---------------------------------------------------------------- Kritisch: Training im Januar
@pytest.mark.parametrize("end", ["2027-01-06", "2027-01-13"])
def test_endgueltiges_modell_im_januar_mit_vollem_kalibrierjahr(env, end):
    sv.train(1, _inputs(end))
    reg = Registry()
    m = reg.load(reg.pointer("aktuell:tree"))
    assert m.meta["zeilen_kalibrierung"] > 1000   # 5 Werte × rund 250 Tage, nicht nur ein paar Januartage


# ---------------------------------------------------------------- Lecks
def test_leckpruefung_erkennt_eingebautes_zukunftsleck(env, monkeypatch):
    real = fe.instrument_features

    def leaky(df, *a, **k):
        f = real(df, *a, **k)
        f["gap"] = (df["close"].shift(-5) / df["open"].shift(-1) - 1).fillna(0.0)
        return f

    ok = sv.train(1, _inputs("2025-06-30"))
    assert ok["leckpruefung"]["ok"]
    monkeypatch.setattr(fe, "instrument_features", leaky)
    bad = sv.train(1, _inputs("2025-06-30"))
    assert bad["prognose"]["tree"]["auc"] > 0.95
    assert not bad["leckpruefung"]["ok"]
    assert not any(a["zugelassen"] for a in bad["zulassung"].values())


def _news(end):
    idx = pd.date_range("2016-01-01", end)
    rng = np.random.default_rng(1)
    return pd.DataFrame({c: rng.normal(size=len(idx)) for c in ("tone", "conflict", "tone_us", "tone_eu", "tone_cn")}, index=idx)


def test_nachrichten_live_wie_im_training():
    """Am Abend von t liegt das Archiv nur bis t−1 vor. Live muss derselbe Wert herauskommen wie im Rückblick."""
    t = pd.Timestamp("2018-03-14")
    df = _frame(1, "2017-01-02", "2018-12-31")
    full = fe.instrument_features(df, news=fe.news_frame(_news("2018-12-31")))
    hist = _news("2018-12-31")
    live = fe.instrument_features(df.loc[:t], news=fe.news_frame(hist.loc[: t - pd.Timedelta(days=1)]))
    assert live.loc[t, "news_tone_z"] == pytest.approx(full.loc[t, "news_tone_z"])


def test_nachrichten_ausreisser_begrenzt_und_alte_werte_neutral():
    h = _news("2018-12-31")
    h.loc["2017-06-01":, "tone"] -= 60       # Bruch in der Quelle (wie im echten Archiv Anfang 2015: z bis 49)
    assert fe.news_frame(h).abs().max().max() <= 5
    df = _frame(1, "2017-01-02", "2019-06-28")
    f = fe.instrument_features(df, news=fe.news_frame(_news("2018-12-31")))
    assert f["news_tone_z"].iloc[-1] == 0.0  # Archiv seit Monaten nicht aktualisiert → neutral


# ---------------------------------------------------------------- Fehlerhafte Kurse
@pytest.mark.parametrize("cols, factor", [(["open"], 0.0), (["open", "high", "low", "close"], 0.0), (["open", "high", "low", "close"], 100.0), (["high", "close"], 100.0)])
def test_fehlkurse_erzeugen_keine_scheingewinne(cols, factor):
    _, frames, _, _ = _inputs("2024-12-30")
    frames["S1"].loc["2023-03-15", cols] *= factor
    data = fe.build_dataset(frames, BENCH, horizon=5, min_move=0.02)
    assert np.isfinite(data["fwd"].dropna()).all() and data["fwd"].max() < 1
    assert data["mom5"].abs().max() < 1


def test_doppelte_tage_zaehlen_nur_einmal():
    _, frames, _, _ = _inputs("2024-12-30")
    frames["S1"] = pd.concat([frames["S1"], frames["S1"].iloc[-5:]])
    data = fe.build_dataset(frames, BENCH, horizon=5, min_move=0.02)
    assert not data.duplicated(["date", "sym"]).any()


def test_unvollstaendige_kursdaten_werden_abgelehnt(monkeypatch):
    meta, frames, _, _ = _inputs("2024-12-30", n=9)
    monkeypatch.setattr(st, "universe", lambda: meta)
    monkeypatch.setattr(ea, "industries", lambda s, **k: {})
    monkeypatch.setattr(st, "load_yahoo_ohlc", lambda m: {k: frames[k] for k in ("S1", "S2", BENCH)})
    with pytest.raises(RuntimeError, match="unvollständig"):
        sv.load_inputs()
    monkeypatch.setattr(st, "load_yahoo_ohlc", lambda m: {k: f for k, f in frames.items() if k != BENCH})
    with pytest.raises(RuntimeError, match="MSCI"):
        sv.load_inputs()


class _Clock(datetime):
    fixed = None

    @classmethod
    def now(cls, tz=None):
        return cls.fixed.astimezone(tz) if tz else cls.fixed.replace(tzinfo=None)


def _at(monkeypatch, text):
    _Clock.fixed = _Clock.fromisoformat(text)
    monkeypatch.setattr(sv, "datetime", _Clock)


def test_laufende_tageskerze_wird_nicht_verwendet(monkeypatch):
    meta, frames, _, _ = _inputs("2026-12-22", n=2)
    meta["S1"]["usd"] = True
    monkeypatch.setattr(st, "universe", lambda: meta)
    monkeypatch.setattr(ea, "industries", lambda s, **k: {})
    monkeypatch.setattr(st, "load_yahoo_ohlc", lambda m: {k: f.copy() for k, f in frames.items()})
    for now, eu, us in (("2026-12-22T11:00:00+01:00", 21, 21), ("2026-12-22T19:00:00+01:00", 22, 21), ("2026-12-22T22:45:00+01:00", 22, 22)):
        _at(monkeypatch, now)
        got = sv.load_inputs()[1]
        assert (got["S0"].index[-1].day, got["S1"].index[-1].day) == (eu, us)


# ---------------------------------------------------------------- Kennzahlen
def test_sortino_nach_lehrbuch_und_cagr_nach_kalender():
    d = np.random.default_rng(0).normal(0.0005, 0.01, 2520)
    eq = 5000 * np.cumprod(1 + d)
    s = st.stats(eq, 5000)
    assert s["sortino"] == pytest.approx(d.mean() / math.sqrt((np.minimum(d, 0) ** 2).mean()) * math.sqrt(252), rel=1e-6)
    # Kalender aus Xetra + US-Börsen hat rund 261 Tage je Jahr, nicht 252
    meta, frames, _, _ = _inputs("2026-12-31", "2015-01-01", n=1)
    panel = st.build_panel(frames, meta)
    rm = ev.default_rm()
    P = pd.DataFrame({"date": panel.dates, "sym": "S0", "p": 0.0})
    years = list(range(2016, 2027))
    assert st.span_years(panel, years) == pytest.approx(11, abs=0.05)
    assert "cagr" in ev.trade(panel, P, years, load_config(), rm)
    assert st.stats(np.array([5000.0, 10000.0]), 5000, years=10)["cagr"] == pytest.approx(2 ** 0.1 - 1)


# ---------------------------------------------------------------- Handel
def _calm_and_wild(n_wild=12):
    """Zwölf stark schwankende Werte (Position zu klein) vor einem ruhigen – alle mit derselben Prognose."""
    idx = pd.bdate_range("2023-01-02", "2024-12-31")
    frames, meta = {}, {}
    for k in range(n_wild + 1):
        wild = k < n_wild
        r = 0.05 if wild else 0.01
        c = np.full(len(idx), 20.0) * (1 + np.arange(len(idx)) * (1e-5 if wild else 1e-3))
        frames[f"A{k:02d}"] = pd.DataFrame({"open": c, "high": c * (1 + r / 2), "low": c * (1 - r / 2), "close": c, "volume": 1e6}, index=idx)
        meta[f"A{k:02d}"] = {"kind": "aktie", "name": str(k), "id": str(k)}
    return frames, meta


def test_gleiche_prognose_entscheidet_nicht_nach_alphabet():
    frames, meta = _calm_and_wild()
    panel = st.build_panel(frames, meta)
    s, e = st.year_bounds(panel, 2024)
    P = np.full(panel.o.shape, 0.61)
    r = st.simulate(panel, P >= 0.6, P < 0.5, s, e, rm=ev.default_rm(), rank=P)
    assert any(x["side"] == "buy" and x["ok"] and x["id"] == "A12" for x in r["log"])


def test_bericht_nennt_gruende_fuer_abgelehnte_kaeufe():
    frames, meta = _calm_and_wild()
    panel = st.build_panel(frames, meta)
    preds = pd.concat([pd.DataFrame({"date": panel.dates, "sym": s, "p": 0.61}) for s in panel.ids])
    r = ev.trade(panel, preds, [2024], load_config(), ev.default_rm())
    assert any("Gebühr über 1 %" in k and n > 0 for k, n in r["abgelehnt"].items())
    assert r["kaufsignale"] > r["trades"]


# ---------------------------------------------------------------- Prognosen


class _Const:
    kind, params = "tree", {}

    def __init__(self, p, meta=None):
        self.p, self.meta = p, meta or {}

    def predict(self, X):
        return np.full(len(X), self.p)


def _register(p, meta=None):
    reg = Registry()
    for k in ("svm", "tree", "base"):
        v = reg.save(k, _Const(0.3 if k == "base" else p, meta), level=1, data_from="a", data_to="b", n_rows=1, params={},
                     metrics={"bewertung": 0.1}, admitted=k != "base", reason="")
        if k != "base":
            reg.promote_if_better(k, v, 0.1, True)


def test_kein_kaufsignal_auf_alten_kursen(env, monkeypatch):
    _register(0.7)
    meta, frames, h, i = _inputs("2026-12-22")
    frames["S1"] = frames["S1"].loc[:"2026-12-15"]
    _at(monkeypatch, "2026-12-22T23:00:00+01:00")
    rows = {r["symbol"]: r for r in sv.predict((meta, frames, h, i))["prognosen"]}
    assert rows["S0"]["status"] == "Kaufsignal"
    assert rows["S1"]["datenqualitaet"] == "veraltet" and not rows["S1"]["status"].startswith("Kaufsignal")
    # alle Kurse gleich alt: auch dann veraltet, nicht „ausreichend“
    _at(monkeypatch, "2027-01-20T23:00:00+01:00")
    assert {r["datenqualitaet"] for r in sv.predict((meta, frames, h, i))["prognosen"]} == {"veraltet"}


def test_alter_marktindex_wird_vermerkt(env, monkeypatch):
    """Echter Fall vom 22.12.2026: US-Werte bis 22.12., MSCI-World-ETF nur bis 17.12."""
    _register(0.7)
    meta, frames, h, i = _inputs("2026-12-22")
    frames[BENCH] = frames[BENCH].loc[:"2026-12-17"]
    _at(monkeypatch, "2026-12-22T23:00:00+01:00")
    rows = {r["symbol"]: r for r in sv.predict((meta, frames, h, i))["prognosen"]}
    assert rows["S0"]["datenqualitaet"] == "Marktdaten veraltet" and not rows["S0"]["status"].startswith("Kaufsignal")


def test_kaufschwelle_live_wie_im_handelstest(env, monkeypatch):
    _register(0.58, {"schwelle": 0.55})
    _at(monkeypatch, "2026-12-22T23:00:00+01:00")
    out = sv.predict(_inputs("2026-12-22"))
    assert out["schwelle"] == 0.55 and out["prognosen"][0]["status"] == "Kaufsignal"


# ---------------------------------------------------------------- Dauerdienst
class _Stop(BaseException):
    pass


def _worker(monkeypatch, env, *, start, state=None, raw=None, fail=(), kill=(), hours=0, steps=30):
    """Lässt worker() mit Attrappen laufen und gibt die Folge der Aufgaben zurück."""
    d = env / "models"
    d.mkdir(exist_ok=True)
    if state is not None or raw is not None:
        (d / "worker.json").write_text(raw if raw is not None else json.dumps(state))
    calls = []
    _at(monkeypatch, start)

    def job(name):
        def run(*a, **k):
            n = f"{name} {a[0]}" if name == "train" else name
            calls.append((n, _Clock.fixed))
            if len(calls) >= steps:
                raise _Stop
            if n in kill:
                raise _Stop          # wie SIGKILL: kein except-Zweig läuft
            if n in fail:
                raise ValueError("kaputt")
            _Clock.fixed = _Clock.fixed + timedelta(hours=hours if name == "train" else 0)
            return {}
        return run

    def sleep(s):
        _Clock.fixed = _Clock.fixed + timedelta(seconds=s)
        calls.append(("sleep", _Clock.fixed))
        if len(calls) >= steps:
            raise _Stop

    monkeypatch.setattr(sv, "load_inputs", lambda: ({}, {}, None, {}))
    monkeypatch.setattr(sv, "train", job("train"))
    monkeypatch.setattr(sv, "predict", job("predict"))
    monkeypatch.setattr(sv, "earnings_job", job("earnings"))
    monkeypatch.setattr(sv, "gegenwind_job", job("gegenwind"))
    monkeypatch.setattr(sv.time, "sleep", sleep)
    with pytest.raises(_Stop):
        sv.worker()
    return calls


def _done(day="2026-12-22", **kw):
    return {"prognose_tag": day, "quartale_tag": "2026-12-23", "training": "2026-12-22T10:00:00+01:00", "stufen_erledigt": [1], **kw}


def test_dienst_normaler_ablauf_und_neustart(monkeypatch, env):
    names = [n for n, _ in _worker(monkeypatch, env, start="2026-12-23T10:00:00+01:00", state=_done(), steps=5)]
    assert names[:4] == ["train 2", "train 3", "train 4", "sleep"]
    names = [n for n, _ in _worker(monkeypatch, env, start="2026-12-23T10:00:00+01:00", state=None, steps=3)]
    assert names[0] == "sleep"                # Zustand vom ersten Lauf gilt weiter


def test_dienst_ueberspringt_stufe_nach_abbruch_durch_speichermangel(monkeypatch, env):
    """Speichergrenze: systemd beendet den Prozess hart, der except-Zweig läuft nie. Früher: Endlosschleife."""
    seen = []
    state = _done(stufen_erledigt=[1, 2, 3])
    for _ in range(4):                        # vier Neustarts durch systemd
        seen += [n for n, _ in _worker(monkeypatch, env, start="2026-12-23T10:00:00+01:00", state=state, kill=("train 4",), steps=4)]
        state = None                          # danach gilt die gespeicherte Datei
    assert seen.count("train 4") == 2 and "sleep" in seen


def test_dienst_startet_mit_beschaedigter_zustandsdatei(monkeypatch, env):
    assert _worker(monkeypatch, env, start="2026-12-23T10:00:00+01:00", raw='{"prognose_tag": "2026-', steps=3)


def test_dauerfehler_blockiert_andere_aufgaben_nicht(monkeypatch, env):
    st0 = _done()
    st0.pop("quartale_tag")
    c = _worker(monkeypatch, env, start="2026-12-23T10:00:00+01:00", state=st0, fail=("earnings",), steps=14)
    names = [n for n, _ in c]
    assert names.count("earnings") <= 4 and "train 2" in names


def test_dauerfehler_beim_training_rechnet_nicht_alle_zehn_minuten(monkeypatch, env):
    st0 = _done(training="2026-12-01T10:00:00+01:00", stufen_erledigt=[1, 2, 3, 4])
    c = _worker(monkeypatch, env, start="2026-12-23T08:00:00+01:00", state=st0, fail=("train 1",), steps=40)
    t = [when for n, when in c if n == "train 1"]
    assert len([x for x in t if x - t[0] < timedelta(hours=6)]) == 3


def test_prognose_wird_nach_langem_training_nachgeholt(monkeypatch, env):
    """Stufe 2 läuft von 20 Uhr bis 4 Uhr: Die Prognose von 22:45 Uhr darf nicht ausfallen."""
    c = _worker(monkeypatch, env, start="2026-12-23T20:00:00+01:00", state=_done(), hours=8, steps=5)
    names = [n for n, _ in c]
    assert names[0] == "train 2" and "predict" in names[1:4]


def test_fehler_bei_gegenwind_wiederholt_nicht_das_training(monkeypatch, env):
    st0 = _done(training="2026-12-01T10:00:00+01:00")
    names = [n for n, _ in _worker(monkeypatch, env, start="2026-12-23T10:00:00+01:00", state=st0, fail=("gegenwind",), steps=8)]
    assert names.count("train 1") == 1


# ---------------------------------------------------------------- Quartalszahlen
class _Src:
    name = "Test"

    def __init__(self, prof, dates=None):
        self.prof, self.d = prof, dates or {}

    def profile(self, s):
        if isinstance(self.prof[s], Exception):
            raise self.prof[s]
        return self.prof[s]

    def dates(self, s):
        return self.d.get(s, pd.DataFrame())


PROF = {"A": {"industry": "Software", "market_cap": 9, "name": "Alpha"}, "B": {"industry": "Software", "market_cap": 1, "name": "Beta"}}
META = {s: {"kind": "aktie", "name": p["name"], "id": s} for s, p in PROF.items()}


def _cal(when, eps, now):
    d = {"A": pd.DataFrame({"eps_est": [1.0], "eps": [eps]}, index=pd.DatetimeIndex([when]))}
    return ea.calendar(META, None, source=_Src(PROF, d), now=pd.Timestamp(now).to_pydatetime())


def test_ohne_gemeldete_zahl_keine_behauptung_veroeffentlicht(env):
    today = _cal("2026-11-10T00:00-05:00", np.nan, "2026-11-10T09:00Z")   # Quelle nennt nur den Tag
    assert len(today["termine"]) == 1 and not today["veroeffentlicht"]
    past = _cal("2026-11-10T07:00-05:00", np.nan, "2026-11-10T15:00Z")
    assert past["veroeffentlicht"][0]["bestaetigt"] is False
    assert "hat Quartalszahlen veröffentlicht" not in past["warnungen"][0]["text"]
    ok = _cal("2026-11-10T07:00-05:00", 1.2, "2026-11-10T15:00Z")
    assert "hat Quartalszahlen veröffentlicht" in ok["warnungen"][0]["text"]


def test_kursreaktion_am_richtigen_handelstag():
    idx = pd.bdate_range("2026-09-01", "2026-12-22")
    df = pd.DataFrame({"close": np.arange(len(idx)) + 100.0, "volume": 1.0}, index=idx)
    tag = lambda t, s: ea._reaction(df, pd.Timestamp(t), s)["tag"]  # noqa: E731
    assert tag("2026-11-10T16:05-05:00", "MSFT") == "2026-11-11"
    assert tag("2026-11-10T09:05-05:00", "MSFT") == "2026-11-10"      # vor US-Handelsstart (15:05 deutscher Zeit)
    assert tag("2026-11-10T15:40+01:00", "SAP.DE") == "2026-11-10"    # mitten im Xetra-Handel
    assert tag("2026-11-10T17:45+01:00", "MC.PA") == "2026-11-11"


def test_branchen_werden_nach_stoerung_neu_abgefragt(env):
    ea.load_profiles(["A", "B"], source=_Src({"A": RuntimeError("429"), "B": {"industry": None}}))
    assert ea.load_profiles(["A", "B"], source=_Src(PROF))["A"]["industry"] == "Software"
    # eine Störung bei der Monats-Erneuerung löscht keine bekannte Branche
    ea.load_profiles(["A", "B"], source=_Src({"A": {"industry": None}, "B": {"industry": None}}), max_age_days=0)
    assert ea.load_profiles(["A", "B"], source=_Src({"A": RuntimeError("x"), "B": RuntimeError("x")}))["B"]["industry"] == "Software"
