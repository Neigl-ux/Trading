// AI Daytrading – Positionsgröße und Hebel. Dieselbe Rechnung wie src/tradingagent/daytrading/risiko.py (ein Test vergleicht beide).
// Reihenfolge: Risikobudget → Stop-Abstand → Stückzahl → Positionswert → Hebel. Der Hebel ist immer nur ein Ergebnis.
const ab = (x, schritt) => Math.round(Math.floor(x / schritt + 1e-9) * schritt * 1e8) / 1e8;

export function groesse({ entry, stop, ziele, anteile, klasse, kapital, risikoProzent, maxKapitalProzent, eurJeEinheit = 1 }) {
  const k = klasse.kosten / 100, e = entry * eurJeEinheit, s = stop * eurJeEinheit;
  const leer = { menge: 0, wert: 0, kapital: 0, hebel: 0, risiko: 0, kosten: 0, gewinne: ziele.map(() => 0), gewinnPlan: 0 };
  if (!(kapital > 0 && e > 0 && Math.abs(e - s) > 0)) return { ...leer, grund: "ungültige Eingaben" };
  const verlust = Math.abs(e - s) + k * (e + s), kapMax = kapital * maxKapitalProzent / 100;
  const menge = ab(Math.min(kapital * risikoProzent / 100 / verlust, kapMax * klasse.hebel_max / e), klasse.stueckelung);
  if (menge <= 0) return { ...leer, grund: "eine Einheit wäre für dein Risikobudget schon zu groß" };
  const wert = menge * e, hebel = Math.max(1, Math.ceil(wert / kapMax * 10 - 1e-9) / 10), seite = entry > stop ? 1 : -1;
  const gewinne = ziele.map((z) => menge * (seite * (z * eurJeEinheit - e) - k * (e + z * eurJeEinheit)));
  return { menge, wert, kapital: wert / hebel, hebel, risiko: menge * verlust, kosten: menge * k * 2 * e, gewinne, gewinnPlan: gewinne.reduce((a, g, i) => a + g * anteile[i], 0) };
}
