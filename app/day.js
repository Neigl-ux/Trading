// AI Daytrading: Cockpit, Analyse, Lab, Performance. Zeigt nur, was der Server gemessen hat; erfindet keine Signale.
import { groesse } from "./day-calc.js";

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const x = document.createElement(tag); if (cls) x.className = cls; if (text !== undefined && text !== null) x.textContent = text; return x; };
const nf = (n, min = 0) => { const f = new Intl.NumberFormat("de-DE", { maximumFractionDigits: n, minimumFractionDigits: min }); return { format: (x) => f.format(x).replace("-", "−") }; };
const eur = (x, n = 2) => (x == null ? "–" : `${nf(n, n).format(x)} €`);
const eurS = (x) => (x == null ? "–" : `${x > 0 ? "+" : ""}${eur(x)}`);
const pct = (x, n = 1) => (x == null ? "–" : `${nf(n, 0).format(x * 100)} %`);
const rTxt = (x) => (x == null ? "–" : `${x > 0 ? "+" : x < 0 ? "−" : ""}${nf(2, 2).format(Math.abs(x))} R`);
const kurs = (x, w) => (x == null ? "–" : `${nf(Math.abs(x) >= 1000 ? 1 : Math.abs(x) >= 10 ? 2 : Math.abs(x) >= 1 ? 4 : 6, Math.abs(x) >= 10 && Math.abs(x) < 1000 ? 2 : 0).format(x)}${w ? (w === "EUR" ? " €" : " $") : ""}`);
const uhr = (t) => new Date(t * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
const tagUhr = (t) => new Date(t * 1000).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const dauer = (s) => (s < 60 ? `${s} Sek.` : s < 3600 ? `${s / 60} Min.` : `${s / 3600} Std.`);
const farbe = (x) => (x > 0 ? "up" : x < 0 ? "down" : "");

const STORE = "ta.day";
const eins = { kapital: 5000, risiko: 0.75, limit: 2 };
try { Object.assign(eins, JSON.parse(localStorage.getItem(STORE) || "{}")); } catch {}
const sichern = () => { try { localStorage.setItem(STORE, JSON.stringify(eins)); } catch {} };

const day = { modus: "kurz", pane: "cockpit", daten: {}, test: null, wert: null, detail: {}, filter: "alle", timer: null, uhr: null, chart: null, linien: [], ctx: null, fehler: null, gen: 0 };
const MODUS = { kurz: "bis 5 Minuten", lang: "bis 6 Stunden" };

// ---------- Laden ----------
async function holen() {
  const srv = day.ctx.serverUrl(), m = day.modus;
  if (!srv) { day.fehler = "Kein Server eingetragen. Der Daytrading-Bereich läuft auf deinem Server."; return malen(); }
  try {
    const d = await day.ctx.oeffnen(await day.ctx.fetchRaw(`${srv}/daytrading_${m}.json`, 8000));
    day.daten[m] = d;
    day.fehler = null;
  } catch {
    day.fehler = day.daten[m] ? "Keine Verbindung zum Server" : "Der Server liefert noch keine Daytrading-Daten.";
  }
  if (day.modus === m) malen();
}
async function testLaden() {
  if (day.test) return;
  try { day.test = await day.ctx.fetchRaw("daytrading_test.json", 15000); } catch { day.test = null; }
  malen();
}
export function start(ctx) {
  day.ctx = ctx;
  stop();
  testLaden();
  holen();
  day.timer = setInterval(() => { if (!document.hidden) holen(); }, 5000);
  day.uhr = setInterval(countdown, 1000);
  malen();
}
export function stop() { clearInterval(day.timer); clearInterval(day.uhr); }

document.querySelectorAll("[data-dmodus]").forEach((b) => b.addEventListener("click", () => {
  day.modus = b.dataset.dmodus; day.wert = null;
  document.querySelectorAll("[data-dmodus]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  holen(); malen();
}));
document.querySelectorAll("[data-dpane]").forEach((b) => b.addEventListener("click", () => zeige(b.dataset.dpane)));
function zeige(p) {
  day.pane = p;
  document.querySelectorAll("[data-dpane]").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.dpane === p)));
  for (const q of ["cockpit", "analyse", "lab", "leistung"]) $(`day-${q}`).hidden = q !== p;
  malen();
}

const aktuell = (d) => d && Date.now() / 1000 - d.updated < (day.modus === "kurz" ? 60 : 240);

function malen() {
  const d = day.daten[day.modus];
  const st = $("day-stand");
  st.className = `day-stand ${aktuell(d) ? "an" : "aus"}`;
  st.textContent = d ? (aktuell(d) ? `Server aktiv, Stand ${new Date(d.updated * 1000).toLocaleTimeString("de-DE")}` : `Server meldet sich nicht, letzter Stand ${tagUhr(d.updated)}`) : day.fehler || "Lädt …";
  waechter(d);
  if (day.pane === "cockpit") cockpit(d);
  else if (day.pane === "analyse") analyse(d);
  else if (day.pane === "lab") lab(d);
  else leistung(d);
}

// ---------- Risikowächter (immer sichtbar) ----------
function waechter(d) {
  const b = $("day-risk");
  b.hidden = !d;
  if (!d) return;
  const w = d.waechter;
  const teil = (t, v, c) => { const x = el("div"); x.append(el("span", "", t), el("strong", c, v)); return x; };
  b.replaceChildren(teil("Spielgeld-Konto", eur(w.kapital, 0)), teil("Heute", eurS(w.heute), farbe(w.heute)), teil("Offenes Risiko", `${eur(w.offenes_risiko, 0)} von ${eur(w.risiko_grenze, 0)}`),
    teil("Risikowächter", w.gesperrt ? "gesperrt bis morgen" : "frei", w.gesperrt ? "down" : "up"));
}

// ---------- Cockpit ----------
function cockpit(d) {
  const kopf = $("day-verdikt"), t = day.test && day.test[day.modus];
  kopf.replaceChildren();
  const veraltet = d && !aktuell(d);
  const echt = d && !veraltet ? d.signale : [];
  if (!d || veraltet || !echt.length) {
    kopf.append(el("strong", "day-kein", "KEIN TRADE"), el("p", "", !d ? (day.fehler || "Daten werden geladen.") : veraltet ? "Der Server liefert gerade keine frischen Daten. Mit alten Kursen gibt es keine Signale." : d.kein_trade));
    if (d && !d.freigegeben && t) {
      const g = t.gesamt;
      kopf.append(el("p", "small", `Bisher hat kein Setup den Test mit echten Kursen bestanden${g.trades ? `: Von ${nf(0).format(g.trades)} Trades endeten nach Kosten ${pct(g.trefferquote, 0)} im Plus${t.konto.trades ? `, aus ${eur(t.konto.start, 0)} Spielgeld wurden ${eur(t.konto.ende, 0)}` : ""}` : ""}. Deshalb laufen sie nur zur Probe.`));
    }
  }
  kopf.hidden = !kopf.childNodes.length;
  $("day-signale").replaceChildren(...echt.map((s) => karte(s, d)));
  const proben = d ? d.proben : [];
  $("day-proben-box").hidden = !proben.length;
  $("day-proben-zahl").textContent = proben.length ? String(proben.length) : "";
  $("day-proben").replaceChildren(...proben.map(zeile));
  haltedauer();
  markt(d);
  termine(d);
}

function haltedauer() {
  const box = $("day-dauer"), z = day.test && day.test.zeitfenster;
  box.hidden = !z;
  if (!z) return;
  const ziel = day.modus === "kurz" ? 300 : 3600, bis5 = z.map((k) => ({ k, f: k.fenster.find((f) => f.sekunden === ziel) })).filter((x) => x.f).sort((a, b) => a.f.noetig - b.f.noetig);
  const c = bis5[0];
  const p = $("day-dauer-text");
  p.replaceChildren(el("strong", "", day.modus === "kurz" ? "Die vollen 5 Minuten, nicht Sekunden." : "Eher eine Stunde als Minuten."), document.createTextNode(` Je länger der Trade läuft, desto weiter bewegt sich der Kurs. Die Kosten bleiben gleich.${c ? ` Am günstigsten ist dafür „${c.k.name}“: Du müsstest in ${c.f.noetig > 1 ? "über 100" : nf(0).format(c.f.noetig * 100)} % der Fälle richtig liegen, um bei null zu landen.` : ""}`));
  const dauern = [15, 60, 300, 900, 3600];
  const tb = el("table", "scr-table day-tab"), hd = el("tr");
  hd.append(el("th", "", "Nötige Trefferquote"), ...dauern.map((s) => el("th", "", dauer(s))));
  tb.append(el("thead")); tb.tHead.append(hd);
  const bd = el("tbody");
  for (const k of z) {
    const tr = el("tr"); tr.append(el("td", "", k.name));
    for (const s of dauern) {
      const f = k.fenster.find((x) => x.sekunden === s);
      tr.append(el("td", f ? (f.noetig > 1 ? "down" : f.noetig <= 0.6 ? "up" : "") : "", f ? (f.noetig > 1 ? "unmöglich" : `${nf(0).format(f.noetig * 100)} %`) : "–"));
    }
    bd.append(tr);
  }
  tb.append(bd);
  $("day-dauer-tab").replaceChildren(tb);
}

function karte(s, d) {
  const c = el("article", `card day-karte ${s.seite > 0 ? "long" : "short"}${s.probe ? " probe" : ""}`);
  const kopf = el("header", "day-kopf");
  const l = el("div"); l.append(el("strong", "day-seite", s.seite > 0 ? "LONG" : "SHORT"), el("span", "day-richtung", s.seite > 0 ? "setzt auf steigende Kurse" : "setzt auf fallende Kurse"));
  const r = el("div", "day-score"); r.append(el("strong", "", String(s.score)), el("span", "", "von 100"));
  kopf.append(l, r);
  const name = el("h4", "", `${s.name} (${s.symbol})`);
  const status = { wartet: "wartet auf Einstieg", offen: "Trade läuft" }[s.status] || s.status;
  const art = s.kurs.art === "live" ? "live" : s.kurs.art;
  const sub = el("p", "small", `${s.probe ? "Nur Probe, nicht nachhandeln. " : ""}${s.setup}, ${status}. Kurs ${kurs(s.kurs.kurs, s.waehrung)} (${art}).`);
  const g = groesseFuer(s, d);
  const dl = el("dl", "day-werte");
  const z = (a, b, k) => { const x = el("div"); x.append(el("dt", "", a), el("dd", k || "", b)); dl.append(x); };
  z(s.status === "offen" ? "Eingestiegen bei" : `Einstieg (${s.orderart})`, kurs(s.status === "offen" ? s.einstieg : s.entry, s.waehrung));
  z("Stop-Loss", kurs(s.stop, s.waehrung), "down");
  s.ziele.forEach((x, i) => z(`Ziel ${i + 1}${s.erreicht > i ? " ✓" : ""}`, kurs(x, s.waehrung), "up"));
  z("Chance/Risiko", nf(1).format(s.crv));
  z("Hebel", g.grund ? "–" : g.hebel > 1 ? `${nf(1).format(g.hebel)}-fach` : "ohne");
  if (s.r_jetzt != null) z("Gerade", rTxt(s.r_jetzt), farbe(s.r_jetzt));
  c.append(kopf, name, sub);
  if (s.hinweis) c.append(el("p", "day-warn", s.hinweis));
  if (s.umfeld.alter_min > 2 && day.modus === "lang") c.append(el("p", "day-warn", `Die Kerzen dieses Signals waren beim Erstellen schon ${nf(0).format(s.umfeld.alter_min)} Minuten alt.`));
  c.append(dl);
  const u = el("p", "day-count"); u.dataset.bis = s.status === "wartet" ? s.gueltig_bis : s.ereignisse.length ? s.zeit + s.haltedauer_max_min * 60 + 120 : ""; u.dataset.art = s.status;
  c.append(u);
  const b = el("button", "secondary day-mehr", "Analyse öffnen"); b.type = "button"; b.addEventListener("click", () => { day.wert = s.id; zeige("analyse"); window.scrollTo(0, 0); });
  c.append(b);
  requestAnimationFrame(countdown);
  return c;
}
/** Probe-Trades kompakt: Details stehen in der Analyse. */
function zeile(s) {
  const b = el("button", "day-zeile day-probe"); b.type = "button";
  const l = el("span", "dz-name"), t = el("strong"); t.append(el("span", s.seite > 0 ? "up" : "down", s.seite > 0 ? "Long " : "Short "), document.createTextNode(s.name));
  const u = el("small", "day-count"); u.dataset.bis = s.status === "wartet" ? s.gueltig_bis : s.zeit + s.haltedauer_max_min * 60 + 120; u.dataset.art = s.status;
  l.append(t, u);
  const r = el("span", "dz-kurs"); r.append(el("strong", farbe(s.r_jetzt), s.r_jetzt == null ? kurs(s.entry, s.waehrung) : rTxt(s.r_jetzt)), el("small", "", s.r_jetzt == null ? "Einstieg" : "gerade"));
  b.append(l, r); b.addEventListener("click", () => { day.wert = s.id; zeige("analyse"); window.scrollTo(0, 0); });
  requestAnimationFrame(countdown);
  return b;
}
function countdown() {
  document.querySelectorAll(".day-count").forEach((u) => {
    const rest = Number(u.dataset.bis) - Date.now() / 1000;
    if (!u.dataset.bis) { u.textContent = ""; return; }
    const t = rest >= 3600 ? `${Math.floor(rest / 3600)} Std. ${Math.floor(rest % 3600 / 60)} Min.` : `${Math.floor(rest / 60)}:${String(Math.floor(rest % 60)).padStart(2, "0")} Min.`;
    u.textContent = u.dataset.art === "wartet" ? (rest > 0 ? `Einstieg noch ${t} gültig` : "Einstieg abgelaufen, Ergebnis folgt") : rest > 0 ? `Endet spätestens in etwa ${t}` : "Wird abgerechnet";
  });
}
function groesseFuer(s, d) {
  const fx = s.waehrung === "EUR" ? 1 : d.usd_eur || s.groesse.eur_je_einheit;
  return groesse({ entry: s.entry, stop: s.stop_start, ziele: s.ziele, anteile: s.anteile, klasse: d.klassen[s.klasse_key], kapital: eins.kapital, risikoProzent: eins.risiko, maxKapitalProzent: d.konto.max_kapital_je_trade_prozent, eurJeEinheit: fx });
}

const FILTER = { alle: ["Alle", () => true], auf: ["Bullisch", (m) => m.lage === "bullisch"], ab: ["Bärisch", (m) => m.lage === "bärisch"], seit: ["Seitwärts", (m) => m.lage === "seitwärts"], vola: ["Schwankung hoch", (m) => m.vola >= 1.5], vol: ["Volumen hoch", (m) => m.rvol >= 2] };
function markt(d) {
  const nav = $("day-filter"), alle = d ? d.maerkte : [];
  nav.replaceChildren(...Object.entries(FILTER).map(([k, [t, f]]) => {
    const b = el("button", "", `${t} ${alle.filter(f).length}`); b.type = "button"; b.setAttribute("aria-pressed", String(day.filter === k)); b.addEventListener("click", () => { day.filter = k; markt(d); }); return b;
  }));
  const rows = alle.filter(FILTER[day.filter][1]).sort((a, b) => Number(b.offen) - Number(a.offen) || Math.abs(b.richtung || 0) - Math.abs(a.richtung || 0));
  $("day-markt").replaceChildren(...(rows.length ? rows.map((m) => {
    const b = el("button", "day-zeile"); b.type = "button";
    const l = el("span", "dz-name"); l.append(el("strong", "", m.name), el("small", "", m.fehler || `${m.offen ? (m.art === "live" ? "live" : m.verzoegerung ? `${m.verzoegerung} Min. verzögert` : m.art) : "Börse zu"}${m.rvol >= 2 ? ", viel Volumen" : ""}${m.vola >= 1.5 ? ", starke Schwankung" : ""}`));
    const lage = el("span", `dz-lage ${m.lage === "bullisch" ? "up" : m.lage === "bärisch" ? "down" : ""}`, m.lage || "–");
    const r = el("span", "dz-kurs"); r.append(el("strong", "", kurs(m.kurs, m.waehrung)), el("small", farbe(m.veraenderung), m.veraenderung == null ? "" : `${m.veraenderung > 0 ? "+" : ""}${pct(m.veraenderung, 2)}`));
    b.append(l, lage, r); b.addEventListener("click", () => { day.wert = m.id; zeige("analyse"); window.scrollTo(0, 0); });
    return b;
  }) : [el("p", "small", d ? "Kein Markt in dieser Gruppe." : "Noch keine Daten.")]));
}
function termine(d) {
  const u = $("day-termine");
  if (!d) { u.replaceChildren(); return; }
  if (!d.kalender_bekannt) { u.replaceChildren(el("li", "", "Der Terminkalender ist gerade nicht erreichbar. Prüfe wichtige Termine selbst.")); return; }
  u.replaceChildren(...(d.termine.length ? d.termine.map((t) => { const li = el("li"); li.append(el("strong", "", new Date(t.zeit).toLocaleString("de-DE", { weekday: "short", hour: "2-digit", minute: "2-digit" })), el("span", "", `${t.name} (${t.land})`)); return li; }) : [el("li", "", "Diese Woche stehen keine wichtigen Termine mehr an.")]));
}

// ---------- Analyse ----------
async function analyse(d) {
  const sel = $("day-wahl");
  if (!d) { $("day-an").hidden = true; return; }
  $("day-an").hidden = false;
  if (!day.wert || !d.maerkte.some((m) => m.id === day.wert)) day.wert = (d.signale[0] || d.proben[0] || d.maerkte[0]).id;
  if (sel.dataset.modus !== day.modus) { sel.dataset.modus = day.modus; sel.replaceChildren(...d.maerkte.map((m) => { const o = el("option", "", m.name); o.value = m.id; return o; })); }
  sel.value = day.wert;
  const m = d.maerkte.find((x) => x.id === day.wert), s = [...d.signale, ...d.proben].find((x) => x.id === day.wert);
  const key = `${day.modus}_${day.wert}`, alt = day.detail[key];
  if (!alt || alt.stand !== m.stand) {
    const gen = ++day.gen;
    try {
      const doc = await day.ctx.oeffnen(await day.ctx.fetchRaw(`${day.ctx.serverUrl()}/dt/${encodeURIComponent(key)}.json`, 8000));
      day.detail[key] = { ...doc, stand: m.stand };
    } catch { if (!alt) day.detail[key] = null; }
    if (gen !== day.gen) return;
  }
  zeichnen(day.detail[key], s);
  const ta = $("day-an-text"); ta.replaceChildren();
  const eb = el("dl", "day-werte");
  const z = (a, b, k) => { const x = el("div"); x.append(el("dt", "", a), el("dd", k || "", b)); eb.append(x); };
  for (const [e, r] of Object.entries(m.ebenen || {})) z(e.replace("m", " Min.").replace("h", " Std."), r > 0 ? "aufwärts" : r < 0 ? "abwärts" : "unklar", r > 0 ? "up" : r < 0 ? "down" : "");
  z("Struktur", m.struktur > 0 ? "höhere Hochs/Tiefs" : m.struktur < 0 ? "tiefere Hochs/Tiefs" : "gemischt");
  z("RSI", m.rsi == null ? "–" : nf(0).format(m.rsi)); z("Volumen", m.rvol == null ? "keine Daten" : `${nf(1).format(m.rvol)}-fach`); z("Schwankung", m.vola == null ? "–" : `${nf(1).format(m.vola)}-fach`);
  z("Kaufdruck", m.delta == null ? "nicht messbar" : `${m.delta > 0 ? "Käufer" : "Verkäufer"} +${nf(0).format(Math.abs(m.delta) * 100)} %`, farbe(m.delta));
  ta.append(el("h3", "", "Lage auf mehreren Zeitebenen"), eb);
  if (m.bewegung) {
    const k = d.klassen[m.klasse], kosten = 2 * k.kosten / 100, b5 = m.bewegung.find((x) => x[0] === 5);
    if (b5 && b5[1]) ta.append(el("p", "small", `Hier bewegt sich der Kurs in 5 Minuten im Schnitt um ${pct(b5[1], 2)}. Kauf und Verkauf kosten zusammen etwa ${pct(kosten, 2)}. ${b5[1] < kosten ? "Ein durchschnittlicher 5-Minuten-Trade verliert deshalb Geld, selbst wenn die Richtung stimmt." : "Die Bewegung ist größer als die Kosten."}`));
  }
  if (s) signalText(ta, s, d);
  else ta.append(el("p", "", "Für diesen Wert gibt es gerade kein Setup. Kein Trade."));
}
function signalText(ta, s, d) {
  const g = groesseFuer(s, d);
  ta.append(el("h3", "", `${s.seite > 0 ? "Long" : "Short"}: ${s.setup}${s.probe ? " (nur Probe)" : ""}`));
  const l = (t, x, cls) => { ta.append(el("h4", "", t)); const u = el("ul", cls || "day-liste"); u.append(...x.map((q) => el("li", "", q))); ta.append(u); };
  l("Begründung", s.gruende); l("Risiken und Gegenszenario", s.risiken);
  const dl = el("dl", "day-werte"), z = (a, b, k) => { const x = el("div"); x.append(el("dt", "", a), el("dd", k || "", b)); dl.append(x); };
  ta.append(el("h4", "", `Für dein Kapital von ${eur(eins.kapital, 0)}`));
  if (g.grund) ta.append(el("p", "small", `Nicht handelbar: ${g.grund}.`));
  else {
    z("Stückzahl", nf(6).format(g.menge)); z("Positionswert", eur(g.wert)); z("Eingesetztes Kapital", eur(g.kapital)); z("Hebel", g.hebel > 1 ? `${nf(1).format(g.hebel)}-fach` : "ohne Hebel");
    z("Verlust am Stop", `−${eur(g.risiko)} (${pct(g.risiko / eins.kapital, 2)})`, "down"); g.gewinne.forEach((x, i) => z(`Ergebnis bei Ziel ${i + 1}`, eurS(x), farbe(x)));
    z("Kosten", eur(g.kosten)); ta.append(dl);
    ta.append(el("p", "small", `Der Hebel folgt aus Stop-Abstand und Risikobudget. Einstiegsbereich ${kurs(s.zone[0])} bis ${kurs(s.zone[1])}. Zeitrahmen: ${s.zeitrahmen}. Haltedauer höchstens ${dauer(s.haltedauer_max_min * 60)}`));
  }
  ta.append(el("h4", "", `Signalqualität ${s.score} von 100`));
  const t = el("div", "day-teile");
  for (const x of s.teile) { const r = el("div"); const b = el("i"); b.style.width = `${x.von ? x.punkte / x.von * 100 : 0}%`; const bar = el("span", "bar"); bar.append(b); r.append(el("span", "", x.name), bar, el("span", "n", `${x.punkte}/${x.von}`)); t.append(r); }
  ta.append(t, el("p", "small", "Die Punktzahl beschreibt, wie viele Bedingungen erfüllt sind. Sie ist keine Gewinnwahrscheinlichkeit; im Test hing sie nicht mit dem Ergebnis zusammen."));
  if (s.ereignisse.length) l("Verlauf", s.ereignisse.map((e) => `${uhr(e.zeit)} ${e.text}`));
}
function zeichnen(doc, s) {
  const box = $("day-chart");
  box.hidden = !doc;
  $("day-legende").hidden = !doc;
  if (!doc) return;
  const css = getComputedStyle(document.documentElement), c = (v) => css.getPropertyValue(v).trim();
  if (!day.chart) {
    day.chart = LightweightCharts.createChart(box, {
      autoSize: true, layout: { background: { color: c("--panel") }, textColor: c("--mute"), fontFamily: "Inter, system-ui, sans-serif" }, grid: { vertLines: { color: c("--grid") }, horzLines: { color: c("--grid") } },
      rightPriceScale: { borderColor: c("--line") }, timeScale: { borderColor: c("--line"), timeVisible: true, rightOffset: 4, tickMarkFormatter: (t) => uhr(t) }, crosshair: { mode: 1 },
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false }, localization: { locale: "de-DE", priceFormatter: (p) => kurs(p), timeFormatter: (t) => tagUhr(t) },
    });
    day.kerzen = day.chart.addCandlestickSeries({ upColor: c("--up"), downColor: c("--down"), borderVisible: false, wickUpColor: c("--up"), wickDownColor: c("--down") });
    day.reihen = {};
    for (const [k, f] of [["vwap", "#f5b041"], ["ema20", "#3b82f6"], ["ema50", "#a78bfa"]]) day.reihen[k] = day.chart.addLineSeries({ color: f, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
  }
  const i = Object.fromEntries(doc.spalten.map((k, n) => [k, n]));
  day.kerzen.setData(doc.kerzen.map((r) => ({ time: r[0], open: r[1], high: r[2], low: r[3], close: r[4] })));
  const p = doc.kerzen[doc.kerzen.length - 1][4], st = p >= 1000 ? 1 : p >= 10 ? 2 : p >= 1 ? 4 : 6;
  day.kerzen.applyOptions({ priceFormat: { type: "price", precision: st, minMove: 10 ** -st } });
  for (const k in day.reihen) day.reihen[k].setData(doc.kerzen.filter((r) => r[i[k]] != null).map((r) => ({ time: r[0], value: r[i[k]] })));
  day.linien.forEach((l) => day.kerzen.removePriceLine(l));
  const linie = (price, color, title, stil = 0) => day.linien.push(day.kerzen.createPriceLine({ price, color, title, lineWidth: stil ? 1 : 2, lineStyle: stil, axisLabelVisible: !stil }));
  day.linien = [];
  if (s) { linie(s.einstieg ?? s.entry, c("--accent"), "Einstieg"); linie(s.stop, c("--down"), "Stop"); s.ziele.forEach((z, n) => linie(z, c("--up"), `Ziel ${n + 1}`)); }
  const nah = doc.marken.filter((m) => m.kurs !== p), drueber = nah.filter((m) => m.kurs > p).sort((a, b) => a.kurs - b.kurs).slice(0, 2), drunter = nah.filter((m) => m.kurs < p).sort((a, b) => b.kurs - a.kurs).slice(0, 2);
  for (const m of [...drueber, ...drunter]) linie(m.kurs, "rgba(134,145,163,.7)", m.name, 2);
  const key = `${day.modus}_${doc.id}`;
  if (day.gezeigt !== key) { day.gezeigt = key; day.chart.timeScale().setVisibleLogicalRange({ from: doc.kerzen.length - 70, to: doc.kerzen.length + 4 }); }
  const u = $("day-marken");
  u.replaceChildren(...[...doc.marken].sort((a, b) => b.kurs - a.kurs).map((m) => { const li = el("li"); li.append(el("span", "", m.name), el("strong", m.kurs > p ? "up" : "down", kurs(m.kurs))); return li; }),
    ...doc.fibonacci.map((m) => { const li = el("li"); li.append(el("span", "", m.name), el("strong", "", kurs(m.kurs))); return li; }),
    ...doc.zonen.map((m) => { const li = el("li"); li.append(el("span", "", m.art), el("strong", "", `${kurs(m.von)} – ${kurs(m.bis)}`)); return li; }));
}

// ---------- Lab ----------
function lab(d) {
  const t = day.test && day.test[day.modus], x = $("day-lab-inhalt");
  x.replaceChildren();
  if (!t) { x.append(el("p", "", "Das Testergebnis wird gerade berechnet.")); return; }
  const g = t.gesamt, k = t.konto, frei = t.freigabe.filter((f) => f.freigegeben).length;
  const c1 = el("article", "card"); c1.append(el("h3", "", `Aktive Version: ${d ? d.version : "Basis 1.0"}`));
  c1.append(el("p", "", frei ? `${frei} Setups sind freigegeben.` : "Kein Setup ist freigegeben. Alle laufen nur zur Probe."),
    el("p", "small", `Test von ${datum(t.von)} bis ${datum(t.bis)}: ${nf(0).format(g.trades)} Trades, vor Kosten ${rTxt(g.brutto_r)} je Trade, nach Kosten ${rTxt(g.erwartung_r)}. 1 R ist das geplante Risiko eines Trades.`));
  if (k.trades) c1.append(el("p", "small", `Alle Signale zusammen auf einem Konto: aus ${eur(k.start, 0)} würden ${eur(k.ende, 0)}, größter Rückgang ${pct(k.max_rueckgang)}.`));
  const c2 = el("article", "card"); c2.append(el("h3", "", "Setups im Test"));
  const name = (kl) => (day.test.zeitfenster.find((z) => z.klasse === kl) || { name: kl }).name, SN = { ruecksetzer: "Rücksetzer im Trend", ausbruch: "Ausbruch mit Volumen", fehlausbruch: "Fehlausbruch" };
  for (const f of t.freigabe.filter((q) => q.gesamt.trades)) {
    const q = el("details", "day-setup"), su = el("summary"); su.append(el("span", "", `${SN[f.setup]}, ${name(f.klasse)}`), el("strong", farbe(f.gesamt.erwartung_r), rTxt(f.gesamt.erwartung_r)));
    const u = el("ul", "day-pruef"); u.append(...f.pruefungen.map((p) => { const li = el("li", p.ok ? "ok" : "nein"); li.append(el("span", "", p.name), el("span", "", p.wert)); return li; }));
    q.append(su, el("p", "small", `${f.gesamt.trades} Trades, Trefferquote ${pct(f.gesamt.trefferquote, 0)}, vor Kosten ${rTxt(f.gesamt.brutto_r)}. Zufällige Einstiege: ${rTxt(f.gesamt.zufall_r)}.`), u); c2.append(q);
  }
  x.append(c1, c2, gruppen("Wo es besser und schlechter lief", t.gruppen));
}
const datum = (s) => (s ? new Date(`${s}T12:00:00`).toLocaleDateString("de-DE") : "–");
function gruppen(titel, g) {
  const c = el("article", "card"); c.append(el("h3", "", titel), el("p", "small", "Durchschnitt je Trade nach Kosten. Kleine Gruppen schwanken stark, daraus werden keine Regeln abgeleitet."));
  for (const [n, rows] of Object.entries(g || {})) {
    if (!rows.length) continue;
    const q = el("details", "day-setup"), su = el("summary"); su.append(el("span", "", n)); q.append(su);
    const tb = el("table", "scr-table"), b = el("tbody");
    for (const r of [...rows].sort((a, z) => (n === "Uhrzeit" ? a.name.localeCompare(z.name) : z.erwartung_r - a.erwartung_r))) { const tr = el("tr"); tr.append(el("td", "", r.name), el("td", "", `${r.trades} Trades`), el("td", "", pct(r.trefferquote, 0)), el("td", farbe(r.erwartung_r), rTxt(r.erwartung_r))); b.append(tr); }
    tb.append(b); q.append(tb); c.append(q);
  }
  return c;
}

// ---------- Performance ----------
function leistung(d) {
  const x = $("day-leistung-inhalt"), l = d && d.leistung;
  x.replaceChildren();
  if (!l || !l.trades) { x.append(el("article", "card", "")); x.firstChild.append(el("h3", "", "Noch kein abgeschlossener Trade"), el("p", "small", `Sobald der erste Probe-Trade fertig ist, steht er hier mit Ergebnis, Kosten und Grund.${l && l.verfallen ? ` ${l.verfallen} Signale sind verfallen, weil der Einstieg nicht erreicht wurde.` : ""}`)); return; }
  const k = l.kennwerte, c = el("article", "card"), dl = el("dl", "day-werte"), z = (a, b, q) => { const y = el("div"); y.append(el("dt", "", a), el("dd", q || "", b)); dl.append(y); };
  z("Ergebnis", eurS(l.stand - l.start), farbe(l.stand - l.start)); z("Trades", String(l.trades)); z("Trefferquote", pct(k.trefferquote, 0)); z("Profit Factor", k.profit_factor == null ? "–" : nf(2).format(k.profit_factor));
  z("Je Trade", rTxt(k.erwartung_r), farbe(k.erwartung_r)); z("Vor Kosten", rTxt(k.brutto_r), farbe(k.brutto_r)); z("Größter Rückgang", pct(l.max_rueckgang)); z("Chance/Risiko (Mittel)", nf(1).format(l.crv_mittel));
  c.append(el("h3", "", "Spielgeld-Ergebnis"), dl); x.append(c);
  const j = el("article", "card"); j.append(el("h3", "", "Journal"));
  for (const t of l.letzte) {
    const q = el("details", "day-setup"), su = el("summary"), n = el("span"); n.append(el("strong", t.seite > 0 ? "up" : "down", t.seite > 0 ? "Long " : "Short "), document.createTextNode(t.name)); su.append(n, el("strong", farbe(t.eur), eurS(t.eur)));
    q.append(su, el("p", "small", `${t.setup}, ${tagUhr(t.zeit)} bis ${uhr(t.ende)}. ${kurs(t.einstieg)} → ${kurs(t.ausstieg)}. ${t.grund}. Ergebnis ${rTxt(t.r)}, davon Kosten ${eur(t.kosten)}. Punktzahl ${t.score}, bester Stand ${rTxt(t.beste)}.`)); j.append(q);
  }
  x.append(j, gruppen("Auswertung", l.gruppen));
}

// ---------- Einstellungen ----------
for (const [id, k, min, max] of [["day-kapital", "kapital", 100, 1e6], ["day-risiko", "risiko", 0.1, 1], ["day-limit", "limit", 0.5, 5]]) {
  const f = $(id); f.value = eins[k];
  f.addEventListener("change", () => { const v = Number(String(f.value).replace(",", ".")); if (v >= min && v <= max) { eins[k] = v; sichern(); } f.value = eins[k]; hinweis(); malen(); });
}
function hinweis() { $("day-eins-text").textContent = `Je Trade höchstens ${eur(eins.kapital * eins.risiko / 100)} Verlust. Hör nach ${eur(eins.kapital * eins.limit / 100)} Verlust an einem Tag auf.`; }
hinweis();
$("day-wahl").addEventListener("change", (ev) => { day.wert = ev.target.value; malen(); });
