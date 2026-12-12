# Topband / Victron Gateway — Release v2.07

## Änderungen seit v2.06

- **SD-Karte:** Dateiliste und Löschabfrage folgen der gewählten Dashboard-Sprache, ohne die Liste erneut abzurufen. ([#60](https://github.com/atomi23/Topband-BMS-to-CAN/pull/60))
- **Dashboard:** Bei geänderter Fensterbreite werden die zwischengespeicherten Leistungs- und Energiediagramme auch während eines Datenausfalls neu gezeichnet. Die Warnung zu veralteten Daten bleibt sichtbar. ([#61](https://github.com/atomi23/Topband-BMS-to-CAN/pull/61))
- **BMS-Diagnose:** Nach dem Stellen der Uhr wird die Uhrzeit aus dem tatsächlich beschriebenen Pack zurückgelesen. Eine ältere Anfrage kann das Ergebnis einer neueren Aktion nicht mehr überschreiben. ([#62](https://github.com/atomi23/Topband-BMS-to-CAN/pull/62))

## Downloads

Die Release-Dateien enthalten den Arduino-Quellcode und die drei WLAN-Profile sowie zusammengeführte Flash-Images für LilyGo TCAN485, M5Stack COMMU und Waveshare ESP32-S3 (8 MB Flash). Die `*_merged.bin`-Dateien werden ab Offset `0x0` geflasht. Prüfsummen stehen in `SHA256SUMS.txt`.

[Vollständiger Vergleich v2.06…v2.07](https://github.com/atomi23/Topband-BMS-to-CAN/compare/v2.06...v2.07)
