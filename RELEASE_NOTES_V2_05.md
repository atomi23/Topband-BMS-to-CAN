# Topband / Victron Gateway — Release v2.05

## Änderungen seit v2.04

- **SD-Karte:** Ein hängender Abruf der Dateiliste wird nach fünf Sekunden abgebrochen. Die Oberfläche meldet den Fehler und versucht es beim nächsten Datenabruf erneut. ([#51](https://github.com/atomi23/Topband-BMS-to-CAN/pull/51))
- **Dashboard:** Beim Sprachwechsel während eines Datenausfalls bleiben die letzten CAN-Fehlerdetails sichtbar. Beim Wechsel vom Live-Theme wird der Ladezustandsverlauf im Hintergrund entfernt, damit der Hintergrund des gewählten Themes sichtbar wird. ([#52](https://github.com/atomi23/Topband-BMS-to-CAN/pull/52), [#53](https://github.com/atomi23/Topband-BMS-to-CAN/pull/53))
- **Web-Login:** Das Einstellungsformular verhindert das Speichern von Passwörtern mit mehr als 180 UTF-8-Bytes und zeigt die Bytezahl direkt am Feld an. ([#54](https://github.com/atomi23/Topband-BMS-to-CAN/pull/54))

## Downloads

Die Release-Dateien enthalten den Arduino-Quellcode und die drei WLAN-Profile sowie zusammengeführte Flash-Images für LilyGo TCAN485, M5Stack COMMU und Waveshare ESP32-S3 (8 MB Flash). Die `*_merged.bin`-Dateien werden ab Offset `0x0` geflasht. Prüfsummen stehen in `SHA256SUMS`.

[Vollständiger Vergleich v2.04…v2.05](https://github.com/atomi23/Topband-BMS-to-CAN/compare/v2.04...v2.05)
