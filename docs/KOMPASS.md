# Kompass – eigene ETF-Strategie (Phase 6)


Stand 23.12.2026. Status: **verworfen** (langfristig statt kurzfristig, und die Auswahl schlägt den Zufall nicht); nicht mehr in App und Server enthalten. Forschungscode und jeder Versuch: `forschung/` und Branch `forschung`.

## Regeln (eingefroren)
Zehn Zeiträume (3 bis 12 Monate) stimmen je ETF ab, ob er gestiegen ist. Entscheidung einmal je Woche, Ausführung zur nächsten Eröffnung.
- Kauf ab 80 % Zustimmung, stärkste zuerst (Rendite je Schwankung), höchstens 3 ETFs zu je einem Drittel.
- Verkauf erst bei höchstens 20 % Zustimmung oder 25 % unter dem Höchstkurs seit Kauf.
- ETFs: Nasdaq-100, S&P 500, Stoxx Europe 600, Schwellenländer, Gold, Euro-Staatsanleihen.

Bausteine wie Trend und Schwankung sind bekannt; eigen sind die Abstimmung über alle Zeiträume statt eines ausgesuchten und die „Kostenbremse“ zwischen 80 und 20 %.
Zwei weitere eigene Ideen (Stress-Bremse, Erholungskauf nach Kursstürzen) haben in der Entwicklung nichts verbessert und wurden verworfen.

## Vorgehen
24 Varianten wurden nur an 2005–2014 verglichen (US-ETFs in Euro). Gewählt wurde die Variante mit den besten Nachbarn, danach wurde 2015–2026 einmal geöffnet.

| | Kompass | Vergleich |
|---|---|---|
| 2005–2014 (Entwicklung) | +13,0 % pro Jahr, Rückgang −21 % | S&P 500 in Euro +8,6 %, −51 % |
| 2015–2026 (Prüfung) | +6,9 % pro Jahr, Rückgang −20 % | MSCI World +11,5 %, −34 % |

## Gegenproben 2015–2026
- Alle 24 Varianten im Plus: +6,6 bis +8,4 % pro Jahr.
- Doppelte Gebühr +6,1 %; Ausführung 5 Handelstage später +8,9 %; ohne Nasdaq und Gold +3,9 %.
- 36 Startzeitpunkte über 3 Jahre: 97 % mit Gewinn, aber nur 8 % besser als MSCI World. 5 Jahre: 100 % mit Gewinn, 0 % besser.
- **Zufällige ETF-Auswahl mit gleicher Haltedauer: im Mittel +8,9 % pro Jahr. Kompass schlägt nur 10 % dieser Läufe** (2005–2014 waren es 99,8 %).
- Jahrtausendkrise 2000–2002 (andere US-ETFs, in Dollar): −11,4 % pro Jahr, Rückgang −30 %; S&P 500 −15,6 %, −47 %.
- Mit den unveränderten Phase-4-Regeln: −0,8 % pro Jahr, Kill Switch löst aus. Der enge Stop passt nicht zu einer langsamen Strategie.

## Fazit
Der Gewinn kommt daher, dass die Strategie lange und billig in steigenden ETFs investiert ist, nicht aus einer guten Auswahl. Weiteres Drehen an den Regeln anhand von 2015–2026 wäre Überanpassung; deshalb ist hier Schluss.

## Nebenbefund zu SVM und Entscheidungsbaum
Die reine Schwankungsbreite (ATR in %) erreicht für „mindestens +2 % in 5 Tagen“ eine AUC von 0,623, die Modelle rund 0,60. Für „mindestens −2 %“ sind es ebenfalls 0,623. Die Modelle dürften also vor allem erkennen, dass sich ein Wert stark bewegt, nicht wohin. Seit 23.12.2026 gibt es dafür die Zulassungsprüfung „Mehr als bloße Schwankung“.
