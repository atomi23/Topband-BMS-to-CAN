# Topband / Victron Gateway — Release v2.08

## Änderungen seit v2.07

- **Dashboard (Sprachwechsel):** Beim Wechsel zwischen Deutsch und Englisch während eines Datenausfalls werden die zwischengespeicherten System- und Pack-Statuslabels (z. B. `LADEN`/`CHARGING`, `Keine Daten`/`No data`, `Zellen`/`Cells`) sofort mitübersetzt, ohne eine neue `/data`-Abfrage auszulösen. ([#64](https://github.com/atomi23/Topband-BMS-to-CAN/pull/64))
- **Dashboard (Tastaturbedienung):** Online-Pack-Kopfzeilen in der Listenansicht sind nun native `<button>`-Elemente mit `aria-expanded`, sodass sich Pack-Details und Zellspannungen per Tastatur öffnen und schließen lassen; Fokus und Aufklappzustand bleiben bei Datenaktualisierungen erhalten. ([#65](https://github.com/atomi23/Topband-BMS-to-CAN/pull/65))
- **Einstellungen:** Die Eingabefelder im Einstellungsformular bleiben gesperrt, bis die gespeicherte Konfiguration erstmals über `/data` geladen wurde, sodass frühe Änderungen nicht mehr stillschweigend überschrieben werden. ([#66](https://github.com/atomi23/Topband-BMS-to-CAN/pull/66))

## Downloads

Die Release-Dateien enthalten den Arduino-Quellcode und die drei WLAN-Profile sowie zusammengeführte Flash-Images für LilyGo TCAN485, M5Stack COMMU und Waveshare ESP32-S3 (8 MB Flash). Die `*_merged.bin`-Dateien werden ab Offset `0x0` geflasht. Prüfsummen stehen in `SHA256SUMS.txt`.

[Vollständiger Vergleich v2.07…v2.08](https://github.com/atomi23/Topband-BMS-to-CAN/compare/v2.07...v2.08)
