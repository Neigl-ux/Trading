# Unabhängige Prüfung Phase 6 (Lernmodelle)

Stand 23.12.2026, geprüft wurde Commit `0815ebf`. Der Prüfer hat den Code nicht gebaut.

## Gesamtstatus: NICHT BESTANDEN

- **Technik:** Der geprüfte Stand enthielt einen kritischen Fehler (Training bricht Anfang Januar ab) und mehrere hohe. Sie sind im Patch behoben und mit Tests abgesichert. Ein Lauf mit echten Kursen steht noch aus.
- **Modelle:** Beide bestehen 5 der 11 Zulassungsprüfungen nicht. Ein Mehrwert ist nicht nachgewiesen.
- **Datenlecks:** In den Eingangsgrößen, Zeitfenstern und der Schwellenwahl wurde keines gefunden. Die eingebaute Leck-Prüfung hätte eines aber nicht bemerkt (H1).
- Die Sperre „Nicht freigegeben“ in der App ist richtig. Keine Zulassungsgrenze wurde geändert.
- Nach dem Patch und einem neuen echten Lauf ist für die Technik „Bestanden mit Einschränkungen“ erreichbar. Für Phase 7 reicht das nicht.

## Was getestet wurde

| Bereich | Test | Ergebnis |
|---|---|---|
| Eingangsgrößen | Alle Quellen an Stichtagen abgeschnitten und neu berechnet (künstliche Kurse, echtes Nachrichten-Archiv) | kein Blick in die Zukunft; Nachrichten live einen Tag älter als im Training (M1) |
| Zeitfenster | Zielende gegen Beginn des nächsten Zeitraums, 2 Prüfjahre | keine Überschneidung |
| Skalierung, Auswahl, Kalibrierung, Schwelle | Code gelesen | nur Daten vor dem Prüfjahr |
| USA/Europa | Code gelesen | Entscheidung am Schluss, Ausführung zur nächsten Eröffnung: kein Leck durch spätere US-Schlusskurse |
| Kennzahlen | Brier, ECE, AUC, Log Loss, F1, Profit Factor, Sharpe unabhängig nachgerechnet | richtig; Sortino und Rendite pro Jahr falsch (M2) |
| Bericht | Jahresrenditen, Trades, Profit Factor aus `ki.json` nachgerechnet | in sich stimmig |
| Reproduzierbarkeit | Zwei Läufe mit gleichen Daten | gleich, bis auf die Rechenzeit |
| Versionen | Champion-Wechsel, Wiederherstellung, beschädigte Datei | Wechsel und Wiederherstellung richtig; Schwächen siehe unten |
| Fehlerhafte Daten | Nullkurse, fehlende Kurse, ×100-Fehler, doppelte Tage, leere Reihen | mehrere wurden angenommen (H3) |
| Dauerdienst | `worker()` mit Attrappen: Neustart, harter Abbruch, Dauerfehler, langes Training | mehrere Fehler (H2, M3) |
| Quartalszahlen | Sommerzeit, vor/nach Börsenschluss, nur Datum, keine Zahl | mehrere Fehler (H5, M6, M7) |

Testsuite: vorher 128 Tests, jetzt 156, alle bestanden. Von den 28 neuen Tests schlugen 27 vor der Korrektur fehl; einer sichert den normalen Ablauf ab.

## Fehlerliste

### Kritisch
**K1 – Training bricht Anfang Januar ab (behoben).** Das endgültige Modell wurde am laufenden Kalenderjahr kalibriert. Mit Kursen bis 6.1.2027 gibt es dort keine einzige fertige Zeile: Absturz, danach alle 10 Minuten ein neuer Versuch. Mit Kursen bis 13.1. waren es 40 Zeilen bei 10 Werten, also 4 Tage statt eines Jahres. Jetzt gelten immer die letzten 12 Monate.

### Hoch
- **H1 – Leck-Prüfung war blind (behoben).** Test: Die künftige Rendite wurde als Eingangsgröße eingebaut. Das Modell kam auf AUC 1,0, die Prüfung meldete „unauffällig“. Neu ist eine zweite Prüfung: Die Eingangsgrößen werden mit dem damaligen Wissensstand neu berechnet. Bei einer Abweichung werden die Modelle gesperrt.
- **H2 – Endlosschleife bei Speichermangel (behoben).** Beendet der Server den Dienst an der 9-GB-Grenze hart, wurde kein Fehlversuch gezählt und dieselbe Stufe begann von vorn. Stufe 4 braucht hochgerechnet über 9,6 GB (gemessen: 1,6 GB bei 40.000 Zeilen und 1.500 Komponenten). Jetzt wird sie nach 2 Abbrüchen übersprungen.
- **H3 – Fehlkurse wurden angenommen (behoben).** Eröffnungskurs 0 galt als unendlicher Gewinn und als „positiv“. Ein Kommafehler ×100 brachte im Handelstest 100.452 € aus einem Trade. Jetzt werden solche Kerzen entfernt. Fehlen über 30 % der Werte oder der MSCI World, bricht das Training ab.
- **H4 – Laufende Tageskerze galt als Schlusskurs (behoben).** Ein Training um 11 Uhr nutzte den Zwischenstand von heute.
- **H5 – „Hat Quartalszahlen veröffentlicht“ ohne Zahlen (behoben).** Nennt die Quelle nur den Tag, stand die Meldung schon am Morgen da. Jetzt heißt es „bevorstehend“ oder „Termin verstrichen, noch keine Zahlen“.

### Mittel
- **M1 – Nachrichten (behoben).** Live war der Wert einen Tag älter als im Training. Ein Quellenbruch 2015 ergab z-Werte bis 49; jetzt höchstens 5. Ein Archiv, das älter als 7 Tage ist, zählt neutral.
- **M2 – Kennzahlen (behoben).** Sortino teilte nur durch die Verlusttage (Beispiel 0,81 statt 1,18). Die Rendite pro Jahr rechnete mit 252 statt rund 261 Kalendertagen: MSCI World 11,3 % statt 11,0 %. Betrifft auch Phase 5.
- **M3 – Dauerdienst (behoben).** Ein Dauerfehler blockierte alle anderen Aufgaben. Ein langes Training ließ die Prognose des Abends ausfallen. Eine halb geschriebene Zustandsdatei verhinderte jeden Start. Ein Fehler im Kompass wiederholte das ganze Training.
- **M4 – Kaufsignal trotz alter Kurse (behoben).** Echter Fall vom 22.12.: 23 ETFs, darunter der MSCI World, hatten nur Kurse bis 17.12. Die 78 US-Werte bis 22.12. rechneten mit diesem alten Markt und galten als „ausreichend“.
- **M5 – Andere Kaufschwelle als im Test (behoben).** Live galt fest 60 %, im Handelstest eine jährlich gewählte Schwelle von 55 bis 65 %.
- **M6 – Branchen-Zwischenspeicher (behoben).** Nach einer Störung blieb die Branche bis zu 30 Tage leer.
- **M7 – Kursreaktion am falschen Tag (behoben).** Meldungen ab 15 Uhr deutscher Zeit zählten zum Folgetag, auch mitten im Xetra-Handel.
- **M8 – Reihenfolge bei gleicher Prognose (behoben).** Beim Baum haben viele Werte dieselbe Wahrscheinlichkeit. Von ihnen wurden nur 10 geprüft, ausgewählt nach der Position in der Liste. Jetzt entscheidet das Momentum wie in Phase 5.
- **M9 – Champion bleibt zugelassen (offen).** Besteht eine neue Prüfung nicht, gilt der alte Champion weiter als zugelassen. So ist es im Code gewollt. Derzeit gibt es keinen Champion. Vor Phase 7 entscheiden.
- **M10 – Zwei Prüfungen bestehen durch Nichtstun (offen).** „Besser als Zufall“ und „Größter Rückgang“ besteht der Baum, weil er kaum handelt. Die Zufallskäufe handeln dagegen ständig und zahlen Gebühren.

### Niedrig (offen, außer wo vermerkt)
- Eine beschädigte Modelldatei bricht die Prognose ab. Alte Modelldateien werden nie gelöscht. Für die Wiederherstellung gibt es keinen Befehl.
- Auf GitHub beginnt die Versionsliste bei jedem Lauf neu. „Modellversionen gespeichert“ zeigt dann nur 3.
- US-Eröffnungskurse werden mit dem Eurokurs vom Tagesende umgerechnet.
- Das laufende Jahr zählt in den Jahresquoten wie ein volles Jahr.
- Dauerhafte Kurssprünge, etwa ein nicht bereinigter Aktiensplit, werden nicht erkannt.
- Im Bericht waren alle Kommas der Kopfzeile durch Punkte ersetzt (behoben).

## Warum nur 11 Trades beim Entscheidungsbaum?

Die Vermutung des Entwicklers stimmt, erklärt aber nur einen Teil.

**Rechnung mit `RiskManager.size`:** 1 % Risiko sind 50 €, der Stop liegt 2 × ATR entfernt, die Gebühr von 8 € verlangt mindestens 800 €. Das geht nur bis rund 3,1 % ATR. Bei 4 % ATR bleiben etwa 600 €: abgelehnt. Unter 4.000 € Kontostand ist gar kein Kauf mehr möglich.

**Echte Zahlen:** 9.172 Prognosen lagen ab 55 %, verteilt auf 4 von 11 Jahren.

| Jahr | Prognosen ab 55 % | Schwelle | Trades | Grund |
|---|---|---|---|---|
| 2016 | 2.010 | 60 % | 0 | Prognosen lagen bei 58 %, also unter der Schwelle |
| 2019 | 120 | 55 % | 0 | Konto leer, keine Pause: praktisch nur die Größen- und Gebührenregel möglich |
| 2020 | 4.939 | 55 % | 4 | Größenregel und Plätze |
| 2022 | 2.103 | 55 % | 7 | Größenregel und Plätze |

**Gegenprobe im künstlichen Markt:** 1.628 Signale an nur 29 Tagen ergaben 14 Trades. Ohne Gebührenregel wären es 19 gewesen. Der größere Engpass ist dort also, dass die Signale an wenigen Tagen zusammenfallen: höchstens 5 Positionen, 10 geprüfte Signale je Tag, 5 Tage Mindesthaltedauer.

Wie sich die Gründe 2020 und 2022 genau aufteilen, zeigen die alten Daten nicht. Der Bericht nennt ab dem nächsten Lauf die Zahl der Signale und die Ablehnungsgründe.

## Prognosequalität (echte Prüfjahre 2016–2026)

| | SVM | Baum | Vergleich |
|---|---|---|---|
| AUC | 0,600 | 0,602 | nur Schwankungsbreite (ATR): 0,620 |
| Brier Skill | 0,021 | 0,025 | gegen die Vorjahresrate gerechnet (ab 2017): 0,022 und 0,023 |
| Trefferquote | 71,4 % | 71,3 % | immer „nein“ sagen: 72,0 % |
| Prognose ab 55 %: vorhergesagt / eingetreten | 58 % / 39 % | 60 % / 40 % | |

- Die Modelle lernen etwas, aber vor allem, welche Werte stark schwanken. Eine einzige Kennzahl (ATR) trennt besser.
- Bis etwa 40 % passen Prognose und Wirklichkeit gut zusammen. Dort, wo gekauft würde, sind sie viel zu optimistisch. Schlimmster Fall: Baum 2022, vorhergesagt 62 %, eingetreten 21 %.
- Schwache Jahre: Baum 2022 und SVM 2025 waren schlechter als die Grundrate.

## Handel nach Kosten (Zahlen aus dem alten Lauf)

| | pro Jahr | größter Rückgang | Trades | Gebühren |
|---|---|---|---|---|
| MSCI World halten | +11,0 % | −33,6 % | 1 je Jahr | – |
| Zufall (Median) | −14,1 % | – | – | – |
| Beste Technik aus Phase 5 | −12,0 % | −76,1 % | 506 | 8.096 € |
| SVM | −3,4 % | −32,7 % | 82 | 1.312 € |
| Entscheidungsbaum | −0,4 % | −4,9 % | 11 | 176 € |

Kein Modell zeigt einen wirtschaftlichen Vorteil. Der Baum verliert wenig, weil er kaum handelt. Ein Trade kostet rund 1,8 %, das Ziel von +2 % lässt also kaum Gewinn übrig.

## Nicht prüfbar

- Ein neuer Lauf mit echten Kursen (Yahoo hier nicht erreichbar). Alle Ergebnisse oben stammen aus dem Code vor dem Patch und werden sich etwas ändern.
- Der Dienst auf dem Oracle-Server und sein echter Speicherbedarf.
- Wie stark fehlende, verschwundene Firmen (Survivorship Bias) das Ergebnis verbessern.
- Die Richtigkeit der Yahoo-Termine und Branchen. Einzelprobe Gerresheimer: Die Firma nennt „Dezember 2026“, Yahoo den 23.12.; der genaue Tag ist nicht bestätigt.
- Das Kompass-Ergebnis. Geprüft wurde nur, dass seine vorhandenen Tests bestehen.

## Verbleibende Schwächen

- Das Lernziel passt nicht zum Handel: Gelernt wird „+2 % nach 5 Tagen“, gehandelt wird mit Stop und anderem Ausstieg.
- Nur die 10 stärksten Signale je Tag werden geprüft. Das sind meist die am stärksten schwankenden, also die unhandelbaren.
- Stufe 4 wird auf dem Server voraussichtlich nie fertig. Weniger Komponenten wären sinnvoller.
- Spread und Schlupf sind geschätzt; die Liquidität wird nicht geprüft.
- 10 Zufallsläufe sind wenig für die Grenze „beste 10 %“.

## Nächste Schritte

1. Patch übernehmen, möglichst vor dem ersten Handelstag 2027.
2. Phase 6 und Phase 5 mit echten Kursen neu rechnen und die Zahlen im Bericht ersetzen.
3. Vor Phase 7 über M9 und M10 entscheiden.
