# Gegenwind – eigene Daytrading-Regel (Phase 6)

Stand 23.12.2026. Status: **nicht für Phase 7 freigegeben**, läuft als Vorwärtstest mit Spielgeld. Code: `src/tradingagent/ml/gegenwind.py`, Forschung: `forschung/tag*.py` (Branch `forschung` enthält jeden Lauf).

## Regel (eingefroren)
1. Nur an Paniktagen: Die mittlere Aktie eines Marktes (USA oder Europa) eröffnet mindestens 1,5 % tiefer.
2. Kauf der zwei Aktien mit dem tiefsten Start, wenn ihre Lücke 1,5 bis 4 übliche Tagesspannen (ATR) groß ist. Je Aktie das halbe Konto.
3. Verkauf am selben Abend zum Schlusskurs, vorher nur am Stop drei Tagesspannen unter dem Kauf.
4. Kostenbremse: Die Lücke muss größer sein als die Kosten der Order (8 € je Order, 0,1 % je Seite).

## Vorgehen
Entwickelt nur an 2005–2014, danach 2015–2026 einmal geöffnet. In der Entwicklung verworfen:
- ein Lernmodell (Gradient Boosting und lineare Regression, 72 Varianten): 2008–2014 teils gut, von 2011 bis 2014 allein −4,9 % pro Jahr;
- dieselbe Regel ohne Panik-Bedingung: Kosten fressen das Konto auf.

## Ergebnis nach allen Kosten (Start 5.000 €)
| | 2005–2014 (Entwicklung) | 2015–2026 (Prüfung) |
|---|---|---|
| pro Jahr | +5,4 % | **+6,3 %** (5.000 € → 10.437 €) |
| größter Rückgang | −11,6 % | −9,1 % |
| Trades | 58 | 101 an 57 Tagen |
| Trades mit Gewinn | 64 % | 60 % |
| MSCI World halten | – | +11,5 % pro Jahr, Rückgang −33,6 % |

## Gegenproben 2015–2026
- Alle 9 Varianten der Familie im Plus (+4,2 bis +15,6 % pro Jahr). Die beste wurde bewusst nicht nachträglich übernommen.
- Zufällig gewählte Aktie am selben Morgen: −0,03 % pro Jahr im Mittel; Gegenwind schlägt alle 200 Zufallsläufe.
- USA allein +3,0 %, Europa allein +3,6 % pro Jahr. Ohne die drei besten Trades noch +2.793 € Gewinn, ohne 2020 noch +5.033 €.
- Doppelte Gebühr +3,6 % pro Jahr. Panik-Schwelle nur −0,5 %: −4,0 % pro Jahr.
- Unveränderte Phase-4-Regeln für die Größe (20 % je Position): +1,3 % pro Jahr.

## Die Schwachstelle: der Kaufkurs
- Schlechtere Kurse je Seite: 0,3 % → +4,6 %, 0,5 % → +2,6 %, 0,75 % → 0 %, 1 % → −2,5 % pro Jahr.
- Einstieg eine Stunde später (nur 9 Paniktage seit Januar 2025 prüfbar, 17 Trades): im Mittel +1,1 % statt +4,2 % je Trade vor Kosten. Kosten je Trade rund 0,8 %.
- Ein großer Teil von 2025 kommt von einem Tag (7. April 2025: Rheinmetall und Renk, je rund +25 % vom Start bis zum Abend).

## Weitere Grenzen
- Nur Firmen, die es heute noch gibt. Das schönt gerade eine Regel, die abgestürzte Aktien kauft. Bei US-ETFs, die dieses Problem nicht haben, brachte der Kauf an Paniktagen praktisch nichts (+0,04 % im Mittel).
- 57 Handelstage in 12 Jahren sind wenig. Verlässlich ist erst, was sich im Vorwärtstest bestätigt.
