# AI Daytrading: Reihenfolge der Umsetzung

Aufträge vom 23.12.2026 (drei Teile). Wunsch des Nutzers: erst die Grundlage, dann das Strategielabor, zuletzt die Erweiterungen, damit alles auf sauberen Daten aufbaut. Trades sollen in höchstens 5 Minuten fertig sein, Long und Short.

## Stufe 1: Grundlage (umgesetzt)

Eigener Reiter, 46 Werte (Krypto, US-Futures, Rohstoffe, DAX, US- und deutsche Aktien), Signale mit vollständigem Handelsplan, Hebel aus Stop und Risikobudget, Punktzahl 0 bis 100, zentrale Risikokontrolle, laufende Überwachung, Terminkalender, Journal, Test mit echten Kursen, Freigabe je Setup.

Bewusst anders als im Auftrag, weil es keine kostenlose Quelle gibt:
- DAX-Future: nur der DAX-Index, ohne Volumen.
- US-Futures und Rohstoffe 10 Minuten, Xetra 15 Minuten verzögert. Im 5-Minuten-Betrieb laufen deshalb nur Krypto und US-Aktien.
- Echter Kauf- und Verkaufsdruck nur bei Krypto (Binance). Bei allen anderen Werten steht „nicht messbar“.
- Firmennachrichten fließen noch nicht ein, nur Quartalszahlen und Wirtschaftstermine.

## Stufe 2: Strategielabor (Auftrag Abschnitt 15, nach Freigabe)

Eigene Strategien aus Hypothesen, mehrere Versionen im Wettbewerb, Walk-Forward, Monte-Carlo, Empfindlichkeit, Marktregime, Lernen aus dem Journal. Feste Regel: Jede geprüfte Variante wird gezählt, der letzte Zeitraum bleibt bis zum Schluss unberührt.

Erste Spur aus Stufe 1: US-Aktien, Ausbruch mit Volumen auf 15-Minuten-Kerzen (+0,16 R vor, +0,03 R nach Kosten, nur 78 Trades: noch kein Beleg).

## Stufe 3: Erweiterungen (Auftrag Abschnitt 16, nach Stufe 2)

Marktumfeld (VIX, Zinsen, Währungen, Marktbreite, Nachrichten), Orderflow für Krypto, erweiterte Fehleranalyse, größerer Marktscanner, Ausbau des Risikowächters.
