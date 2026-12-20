# Topband / Victron Gateway — Release v2.10

## Änderungen seit v2.09

- **Ladestand im Standby:** In der Listenansicht bleibt der Ladestand auch im Standby lesbar. Die Farben für Laden und Entladen bleiben unverändert. ([#72](https://github.com/atomi23/Topband-BMS-to-CAN/pull/72))
- **Dokumentsprache:** Beim Laden des Dashboards und beim Sprachwechsel entspricht die HTML-Dokumentsprache der gewählten Sprache (Deutsch oder Englisch). ([#73](https://github.com/atomi23/Topband-BMS-to-CAN/pull/73))

## Downloads

Die Release-Dateien enthalten den Arduino-Quellcode und die drei WLAN-Profile sowie zusammengeführte Flash-Images für LilyGo TCAN485, M5Stack COMMU und Waveshare ESP32-S3 (8 MB Flash). Die `*_merged.bin`-Dateien werden ab Offset `0x0` geflasht. Prüfsummen stehen in `SHA256SUMS.txt`.

[Vollständiger Vergleich v2.09…v2.10](https://github.com/atomi23/Topband-BMS-to-CAN/compare/v2.09...v2.10)
