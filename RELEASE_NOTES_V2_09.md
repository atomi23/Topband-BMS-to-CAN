# Topband / Victron Gateway — Release v2.09

## Änderungen seit v2.08

- **BMS-Service (Pack-Auswahl):** Die Aktionen *Lesen*, *Uhr setzen* und *AutoCfg übernehmen* bleiben gesperrt und senden keine Anfragen mehr, solange noch kein Pack über `/data` geladen bzw. ausgewählt wurde (verhindert versehentliche Zugriffe auf Pack 0). ([#68](https://github.com/atomi23/Topband-BMS-to-CAN/pull/68))
- **Dashboard (7-Tage-Diagramm):** Beim Sprachwechsel (DE/EN) während eines `/data`-Ausfalls wird das zwischengespeicherte 7-Tage-Energiediagramm sofort neu gezeichnet, sodass das „HEUTE“/„TODAY“-Label direkt aktualisiert wird, ohne eine neue Abfrage auszulösen. ([#69](https://github.com/atomi23/Topband-BMS-to-CAN/pull/69))
- **BMS-Service (Uhr stellen):** Schlägt das automatische Rücklesen der Diagnosedaten nach dem erfolgreichen Stellen der BMS-Uhr fehl, bleiben die Schreibbestätigung, das Ziel-Pack (`BMS <id>`) und die Antwortdaten im Statusbereich sichtbar, statt von einer generischen Lesefehlermeldung überschrieben zu werden. ([#70](https://github.com/atomi23/Topband-BMS-to-CAN/pull/70))

## Downloads

Die Release-Dateien enthalten den Arduino-Quellcode und die drei WLAN-Profile sowie zusammengeführte Flash-Images für LilyGo TCAN485, M5Stack COMMU und Waveshare ESP32-S3 (8 MB Flash). Die `*_merged.bin`-Dateien werden ab Offset `0x0` geflasht. Prüfsummen stehen in `SHA256SUMS.txt`.

[Vollständiger Vergleich v2.08…v2.09](https://github.com/atomi23/Topband-BMS-to-CAN/compare/v2.08...v2.09)
