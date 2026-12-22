# Phase 6 – KI-Analyse: Prüfbericht

Stand 2026-12-22. Ausbaustufe 1. 218 Werte. 751.086 Datenzeilen. Prüfjahre 2016–2026.
Ziel: Wahrscheinlichkeit, dass ein Kauf zur Eröffnung des nächsten Handelstags nach 5 Handelstagen mindestens 2 % im Plus liegt.

## Prognosequalität (nur Prüfjahre)

| Modell | AUC | Brier | Brier Skill | Log Loss | ECE | Trefferquote | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| SVM | 0,600 | 0,198 | 0,021 | 0,583 | 0,019 | 71,4 % | 38,9 % | 3,7 % | 6,8 % |
| Entscheidungsbaum | 0,602 | 0,197 | 0,025 | 0,581 | 0,014 | 71,3 % | 41,3 % | 5,9 % | 10,3 % |
| Grundrate | 0,495 | 0,202 | 0,000 | 0,595 | 0,011 | 72,0 % | – | 0,0 % | – |

Brier Skill > 0 heißt: besser als die Grundrate (immer dieselbe Wahrscheinlichkeit). ECE = mittlere Abweichung zwischen Prognose und Eintritt.

## Handel mit den Regeln und Kosten aus Phase 4

| Strategie | pro Jahr | größter Rückgang | Sharpe | Sortino | Profit Factor | Trades | Treffer | Ø Haltedauer | Gebühren |
|---|---|---|---|---|---|---|---|---|---|
| SVM | -3,4 % | -32,7 % | -0,84 | -0,16 | 0,25 | 82 | 26,8 % | 6,1 Tage | 1.312 € |
| Entscheidungsbaum | -0,4 % | -4,9 % | -0,40 | -0,04 | 0,24 | 11 | 36,4 % | 6,1 Tage | 176 € |
| Beste Technik (Phase 5): Mehrheit aus allen sechs | -12,0 % | -76,1 % | -1,18 | -0,68 | 0,50 | 506 | 26,3 % | – | 8.096 € |
| MSCI World halten | +11,0 % | -33,6 % | 0,76 | 0,69 | – | 1 je Jahr | – | – | – |
| Zufällige Käufe (Median, beste 10 % ab) | -14,1 % (-13,2 %) | – | – | – | – | – | – | – | – |

## Zulassung für Phase 7

**SVM: Nicht freigegeben**

- ✗ Genug Testentscheidungen: 82 (Grenze ≥ 100 Trades)
- ✓ Trennschärfe (AUC): 0,600 (Grenze ≥ 0,52)
- ✓ Besser als die Grundrate (Brier Skill): 0,021 (Grenze > 0,0)
- ✓ Stabil über die Jahre: 0,909 (Grenze in ≥ 60% der Jahre besser als Grundrate)
- ✓ Kalibrierung (ECE): 0,019 (Grenze ≤ 0,05)
- ✗ Kalibrierung im Kaufbereich: 0,189 (Grenze Abweichung ≤ 0,1 bei ≥ 200 Fällen (hier 4968))
- ✗ Mehr als bloße Schwankung: -0,020 (Grenze AUC mindestens 0,01 über der reinen Schwankungsbreite)
- ✗ Rendite nach Kosten über MSCI World: -0,034 (Grenze > 0,110)
- ✓ Besser als Zufall (beste 10 %): -0,034 (Grenze > -0,132)
- ✓ Größter Rückgang: -0,327 (Grenze höchstens −35%)
- ✗ Positive Jahre: 0,091 (Grenze ≥ 50%)

**Entscheidungsbaum: Nicht freigegeben**

- ✗ Genug Testentscheidungen: 11 (Grenze ≥ 100 Trades)
- ✓ Trennschärfe (AUC): 0,602 (Grenze ≥ 0,52)
- ✓ Besser als die Grundrate (Brier Skill): 0,025 (Grenze > 0,0)
- ✓ Stabil über die Jahre: 0,909 (Grenze in ≥ 60% der Jahre besser als Grundrate)
- ✓ Kalibrierung (ECE): 0,014 (Grenze ≤ 0,05)
- ✗ Kalibrierung im Kaufbereich: 0,199 (Grenze Abweichung ≤ 0,1 bei ≥ 200 Fällen (hier 9172))
- ✗ Mehr als bloße Schwankung: -0,018 (Grenze AUC mindestens 0,01 über der reinen Schwankungsbreite)
- ✗ Rendite nach Kosten über MSCI World: -0,004 (Grenze > 0,110)
- ✓ Besser als Zufall (beste 10 %): -0,004 (Grenze > -0,132)
- ✓ Größter Rückgang: -0,049 (Grenze höchstens −35%)
- ✗ Positive Jahre: 0,000 (Grenze ≥ 50%)

## Gegenprobe auf Datenlecks

Baum mit zufällig vertauschter Zielgröße trainiert; ohne Leck liegt die AUC bei etwa 0,50.

- 2025: AUC 0,524
- 2026: AUC 0,499

Ergebnis: unauffällig

## Grenzen

- Nur Werte, die es heute gibt (Survivorship Bias): verschwundene Firmen fehlen, das schönt die Ergebnisse eher.
- Branchen-Zuordnung von heute wird auch für die Vergangenheit verwendet (Firmen können früher anders eingeordnet gewesen sein).
- Nachrichten-Signal: weltweite Tageslage aus dem GDELT-Archiv ab April 2013, um einen Tag verzögert; keine Meldungen zu einzelnen Firmen.
- Quartalszahlen fließen (noch) nicht als Eingangsgröße ein: die kostenlose Quelle reicht nicht verlässlich weit zurück.
- Tageskerzen von Yahoo (Dividenden eingerechnet), Ausführung zur Eröffnung des Folgetags mit geschätztem Spread und Schlupf.
- Das Kalibrierjahr dient zugleich der Auswahl der Einstellung; berichtet wird nur das danach folgende, unberührte Prüfjahr.
