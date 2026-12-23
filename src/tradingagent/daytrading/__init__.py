"""AI Daytrading: eigenständiger Bereich (Analyse, Handelsplan, Risiko, Überwachung, Journal).

    config     Einstellungen und Wertelisten (config/daytrading.yaml)
    analyse    Kennzahlen, Zeitebenen, Marktstruktur (nur abgeschlossene Kerzen)
    setups     drei Grund-Setups, Handelsplan, Punktzahl
    risiko     Positionsgröße, Hebel, zentrale Risikokontrolle
    verlauf    Ablauf eines Trades Kerze für Kerze (Rückblick und Live nutzen denselben Code)
    rueckblick Test mit echten Kursen, Freigabe je Setup und Anlageklasse
    kalender   Wirtschaftstermine
    quellen    Kerzen von Binance und Yahoo
    dienst     Dauerdienst auf dem Server

Der Bereich benutzt weder Portfolio noch Ratgeber und kann keine echten Orders erzeugen.
"""
