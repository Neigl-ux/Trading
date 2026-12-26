# AI Daytrading: Test mit echten Kursen

Stand 2026-12-26. Automatisch erzeugt mit `python -m tradingagent daytrading`. R = geplantes Risiko eines Trades (Abstand Einstieg bis Stop).

## Welche Haltedauer ist sinnvoll?

Nötige Trefferquote, um nach Kosten bei null zu landen (Gewinn und Verlust gleich groß). Über 100 % ist ein Gewinn im Schnitt unmöglich.

| Haltedauer | Kryptowährung (Kosten 0,44 %) | Index (Kosten 0,03 %) | Future (Kosten 0,03 %) | Rohstoff-Future (Kosten 0,06 %) | US-Aktie (Kosten 0,16 %) | Deutsche Aktie (Kosten 0,24 %) |
|---|---:|---:|---:|---:|---:|---:|
| 1 s | über 100 % | – | – | – | – | – |
| 5 s | über 100 % | – | – | – | – | – |
| 15 s | über 100 % | – | – | – | – | – |
| 30 s | über 100 % | – | – | – | – | – |
| 1 Min | über 100 % | über 100 % | über 100 % | über 100 % | über 100 % | über 100 % |
| 2 Min | über 100 % | über 100 % | 100 % | 99 % | über 100 % | über 100 % |
| 3 Min | über 100 % | 92 % | 91 % | 90 % | über 100 % | über 100 % |
| 5 Min | über 100 % | 82 % | 81 % | 81 % | 100 % | über 100 % |
| 10 Min | über 100 % | 72 % | 72 % | 71 % | 86 % | über 100 % |
| 15 Min | über 100 % | 67 % | 67 % | 67 % | 80 % | über 100 % |
| 30 Min | über 100 % | 62 % | 62 % | 62 % | 72 % | 90 % |
| 60 Min | über 100 % | 59 % | 58 % | 58 % | 66 % | 78 % |

## Trades bis 5 Minuten

2026-06-06 bis 2026-12-24, Signale auf 1-Minuten-Kerzen, 10902 Trades, 10547 nicht ausgeführt.

Je Trade -0,04 R vor Kosten, -4,14 R nach Kosten. Trefferquote 1,8 %.

Konto mit allen Signalen (nicht nur freigegebenen): 5000 € → 1530 €, größter Rückgang -69,4 %, 848 Trades.

| Anlageklasse | Setup | Trades | vor Kosten | nach Kosten | Zufall | Profit Factor | Status |
|---|---|---:|---:|---:|---:|---:|---|
| krypto | Rücksetzer im Trend | 2913 | +0,03 R | -2,80 R | -4,06 R | 0,00 | nur Probe |
| krypto | Ausbruch mit Volumen | 6738 | -0,07 R | -4,79 R | -7,62 R | 0,00 | nur Probe |
| krypto | Fehlausbruch | 775 | -0,04 R | -5,32 R | -9,11 R | 0,00 | nur Probe |
| aktie_us | Rücksetzer im Trend | 167 | +0,05 R | -0,68 R | -0,83 R | 0,10 | nur Probe |
| aktie_us | Ausbruch mit Volumen | 271 | -0,16 R | -1,36 R | -1,38 R | 0,04 | nur Probe |
| aktie_us | Fehlausbruch | 38 | -0,18 R | -1,69 R | -1,73 R | 0,01 | nur Probe |

## Trades bis 6 Stunden

2025-01-08 bis 2026-12-23, Signale auf 15-Minuten-Kerzen, 436 Trades, 212 nicht ausgeführt.

Je Trade +0,04 R vor Kosten, -0,10 R nach Kosten. Trefferquote 47,9 %.

Konto mit allen Signalen (nicht nur freigegebenen): 5000 € → 4124 €, größter Rückgang -21,3 %, 317 Trades.

| Anlageklasse | Setup | Trades | vor Kosten | nach Kosten | Zufall | Profit Factor | Status |
|---|---|---:|---:|---:|---:|---:|---|
| krypto | Rücksetzer im Trend | 129 | -0,14 R | -0,31 R | -0,47 R | 0,47 | nur Probe |
| krypto | Ausbruch mit Volumen | 15 | +0,10 R | -0,06 R | -0,53 R | 0,88 | nur Probe |
| future | Rücksetzer im Trend | 30 | +0,12 R | +0,03 R | -0,08 R | 1,08 | nur Probe |
| future | Ausbruch mit Volumen | 44 | +0,17 R | +0,04 R | +0,03 R | 1,08 | nur Probe |
| future | Fehlausbruch | 7 | -0,40 R | -0,51 R | -0,03 R | 0,38 | nur Probe |
| rohstoff | Rücksetzer im Trend | 41 | +0,26 R | +0,17 R | -0,08 R | 1,36 | nur Probe |
| rohstoff | Ausbruch mit Volumen | 50 | -0,01 R | -0,14 R | -0,16 R | 0,73 | nur Probe |
| rohstoff | Fehlausbruch | 4 | +0,37 R | +0,21 R | -0,11 R | 1,74 | nur Probe |
| index | Rücksetzer im Trend | 2 | +0,58 R | +0,50 R | -0,04 R | 2,46 | nur Probe |
| aktie_us | Rücksetzer im Trend | 24 | -0,09 R | -0,22 R | -0,25 R | 0,53 | nur Probe |
| aktie_us | Ausbruch mit Volumen | 76 | +0,19 R | +0,05 R | -0,07 R | 1,13 | nur Probe |
| aktie_us | Fehlausbruch | 2 | -0,33 R | -0,47 R | -0,42 R | 0,16 | nur Probe |
| aktie_de | Rücksetzer im Trend | 9 | -0,06 R | -0,23 R | +0,06 R | 0,65 | nur Probe |
| aktie_de | Ausbruch mit Volumen | 3 | +0,03 R | -0,12 R | -0,11 R | 0,65 | nur Probe |

## Grenzen

- Yahoo liefert 5-Minuten-Kerzen nur 60 Tage und 1-Minuten-Kerzen nur 28 Tage zurück. Der Server sammelt ab jetzt weiter; die Datenbasis wächst.
- Kosten sind Annahmen (config/daytrading.yaml). Spread und Ausführung können in schnellen Phasen deutlich schlechter sein.
- Termine wurden im Rückblick nicht berücksichtigt, weil es keine kostenlose Historie dazu gibt.
- Bei Kurz-Trades beginnt der Einstieg frühestens eine Minute nach dem Signal (Reaktionszeit).
