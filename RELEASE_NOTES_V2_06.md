# Topband / Victron Gateway — Release v2.06

## Änderungen seit v2.05

- **Dashboard:** Beim Sprachwechsel während eines Datenausfalls bleibt der konkrete SD-Fehler sichtbar, etwa eine fehlende Karte oder ein Schreibfehler. ([#56](https://github.com/atomi23/Topband-BMS-to-CAN/pull/56))
- **BMS-Diagnose:** Wenn keiner der sechs Lesevorgänge verwertbare Daten liefert, meldet die Oberfläche einen Lesefehler statt eines Erfolgs. Teilergebnisse bleiben verfügbar. ([#57](https://github.com/atomi23/Topband-BMS-to-CAN/pull/57))
- **SD-Karte:** Die Dateiliste lässt sich manuell aktualisieren, ohne die Seite neu zu laden. So kann eine neu angelegte `log.csv` heruntergeladen werden, ohne ungespeicherte Einstellungen zu verlieren. ([#58](https://github.com/atomi23/Topband-BMS-to-CAN/pull/58))

## Downloads

Die Release-Dateien enthalten den Arduino-Quellcode und die drei WLAN-Profile sowie zusammengeführte Flash-Images für LilyGo TCAN485, M5Stack COMMU und Waveshare ESP32-S3 (8 MB Flash). Die `*_merged.bin`-Dateien werden ab Offset `0x0` geflasht. Prüfsummen stehen in `SHA256SUMS`.

[Vollständiger Vergleich v2.05…v2.06](https://github.com/atomi23/Topband-BMS-to-CAN/compare/v2.05...v2.06)
