# Phase 6 – KI-Analyse: Prüfbericht

Stand 2026-12-27, Ausbaustufe 1, 218 Werte, 751.553 Datenzeilen, Prüfjahre 2016–2026.
Ziel: Wahrscheinlichkeit, dass ein Kauf zur Eröffnung des nächsten Handelstags nach 5 Handelstagen mindestens 2 % im Plus liegt.

## Prognosequalität (nur Prüfjahre)

| Modell | AUC | Brier | Brier Skill | Log Loss | ECE | Trefferquote | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| SVM | 0,598 | 0,198 | 0,020 | 0,584 | 0,020 | 71,3 % | 38,8 % | 3,8 % | 6,9 % |
| Entscheidungsbaum | 0,601 | 0,198 | 0,024 | 0,581 | 0,015 | 71,2 % | 41,3 % | 5,9 % | 10,3 % |
| Grundrate | 0,495 | 0,202 | 0,000 | 0,595 | 0,011 | 71,9 % | – | 0,0 % | – |

Brier Skill > 0 heißt: besser als die Grundrate (immer dieselbe Wahrscheinlichkeit). ECE = mittlere Abweichung zwischen Prognose und Eintritt.

## Handel mit den Regeln und Kosten aus Phase 4

| Strategie | pro Jahr | größter Rückgang | Sharpe | Sortino | Profit Factor | Trades | Treffer | Ø Haltedauer | Gebühren |
|---|---|---|---|---|---|---|---|---|---|
| SVM | -3,7 % | -34,5 % | -0,91 | -1,03 | 0,23 | 83 | 24,1 % | 6,0 Tage | 1.328 € |
| Entscheidungsbaum | -0,4 % | -4,9 % | -0,59 | -0,65 | 0,12 | 11 | 18,2 % | 7,2 Tage | 176 € |
| Beste Technik (Phase 5): Mehrheit aus allen sechs | -12,3 % | -76,2 % | -1,18 | -1,45 | 0,50 | 506 | 26,1 % | – | 8.096 € |
| MSCI World halten | +11,6 % | -33,6 % | 0,78 | 1,07 | – | 1 je Jahr | – | – | – |
| Zufällige Käufe (Median, beste 10 % ab) | -14,4 % (-13,4 %) | – | – | – | – | – | – | – | – |

Warum aus Kaufsignalen oft kein Trade wird (Phase-4-Regeln):

- SVM: 4049 Signale, 83 Trades. Abgelehnt: 1481× Gebühr über 1 % des Betrags (Position zu klein); 98× Strategie pausiert bis einschließlich … (5 Verluste in Folge); 31× Positionsgröße wäre 0 Stück
- Entscheidungsbaum: 2223 Signale, 11 Trades. Abgelehnt: 143× Gebühr über 1 % des Betrags (Position zu klein); 13× Positionsgröße wäre 0 Stück; 1× Tagesverlust von 2 % erreicht, heute keine neuen Trades
- Je Tag werden höchstens die 10 stärksten Signale geprüft, und höchstens 5 Positionen sind gleichzeitig offen.

## Zulassung für Phase 7

**SVM: Nicht freigegeben**

- ✗ Genug Testentscheidungen: 83 (Grenze ≥ 100 Trades)
- ✓ Trennschärfe (AUC): 0,598 (Grenze ≥ 0,52)
- ✓ Besser als die Grundrate (Brier Skill): 0,020 (Grenze > 0,0)
- ✓ Stabil über die Jahre: 0,909 (Grenze in ≥ 60% der Jahre besser als Grundrate)
- ✓ Kalibrierung (ECE): 0,020 (Grenze ≤ 0,05)
- ✗ Kalibrierung im Kaufbereich: 0,191 (Grenze Abweichung ≤ 0,1 bei ≥ 200 Fällen (hier 5163))
- ✗ Mehr als bloße Schwankung: -0,021 (Grenze AUC mindestens 0,01 über der reinen Schwankungsbreite)
- ✗ Rendite nach Kosten über MSCI World: -0,037 (Grenze > 0,116)
- ✓ Besser als Zufall (beste 10 %): -0,037 (Grenze > -0,134)
- ✓ Größter Rückgang: -0,345 (Grenze höchstens −35%)
- ✗ Positive Jahre: 0,091 (Grenze ≥ 50%)

**Entscheidungsbaum: Nicht freigegeben**

- ✗ Genug Testentscheidungen: 11 (Grenze ≥ 100 Trades)
- ✓ Trennschärfe (AUC): 0,601 (Grenze ≥ 0,52)
- ✓ Besser als die Grundrate (Brier Skill): 0,024 (Grenze > 0,0)
- ✓ Stabil über die Jahre: 0,909 (Grenze in ≥ 60% der Jahre besser als Grundrate)
- ✓ Kalibrierung (ECE): 0,015 (Grenze ≤ 0,05)
- ✗ Kalibrierung im Kaufbereich: 0,200 (Grenze Abweichung ≤ 0,1 bei ≥ 200 Fällen (hier 9172))
- ✗ Mehr als bloße Schwankung: -0,019 (Grenze AUC mindestens 0,01 über der reinen Schwankungsbreite)
- ✗ Rendite nach Kosten über MSCI World: -0,004 (Grenze > 0,116)
- ✓ Besser als Zufall (beste 10 %): -0,004 (Grenze > -0,134)
- ✓ Größter Rückgang: -0,049 (Grenze höchstens −35%)
- ✗ Positive Jahre: 0,000 (Grenze ≥ 50%)

## Gegenprobe auf Datenlecks

Baum mit zufällig vertauschter Zielgröße trainiert; ohne Leck liegt die AUC bei etwa 0,50.

- 2025: AUC 0,524
- 2026: AUC 0,504

Zweite Prüfung: Eingangsgrößen an zwei Stichtagen nur mit den damals vorhandenen Daten neu berechnet (417 Zeilen). Keine Abweichung.

Ergebnis: unauffällig

## Grenzen

- Nur Werte, die es heute gibt (Survivorship Bias): verschwundene Firmen fehlen, das schönt die Ergebnisse eher.
- Branchen-Zuordnung von heute wird auch für die Vergangenheit verwendet (Firmen können früher anders eingeordnet gewesen sein).
- Nachrichten-Signal: weltweite Tageslage aus dem GDELT-Archiv ab April 2013, um einen Tag verzögert; keine Meldungen zu einzelnen Firmen.
- Quartalszahlen fließen (noch) nicht als Eingangsgröße ein: die kostenlose Quelle reicht nicht verlässlich weit zurück.
- Tageskerzen von Yahoo (Dividenden eingerechnet), Ausführung zur Eröffnung des Folgetags mit geschätztem Spread und Schlupf.
- Das Kalibrierjahr dient zugleich der Auswahl der Einstellung; berichtet wird nur das danach folgende, unberührte Prüfjahr.
