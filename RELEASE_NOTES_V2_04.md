# Topband / Victron Gateway — Release v2.04

## Änderungen seit v2.03

- **Weboberfläche:** Optionaler Login im normalen WLAN (Benutzername `admin`); der Setup-Hotspot bleibt ohne Login erreichbar ([#48](https://github.com/atomi23/Topband-BMS-to-CAN/pull/48)). Ladestand und Stromlimits werden eindeutiger angezeigt. Pack-Ansicht und Service-Auswahl bleiben bei Aktualisierungen stabil, Offline-Packs bleiben beim Grid-/Listenwechsel sichtbar. Bei stockendem `/data` warnt das Dashboard und beendet hängende Abrufe, statt sie zu stapeln. Einstellungen lassen sich erst nach dem Laden speichern, und Karten im Custom-Layout lassen sich nur im Bearbeitungsmodus verschieben, ohne dass Polling oder Verschieben das Diagramm unterbricht. (#5, #18, #20, #22, #24, #27, #30, #31, #35, #41, #45)
- **BMS und CAN:** Maximal 16 Packs; der CAN-Takt läuft unabhängig vom RS485-Polling. Ladesperren haben Vorrang vor Erhaltungsladung, deren Strom bei 99 % SoC das wirksame Ladelimit nicht überschreitet. Die Temperaturbegrenzung ist unabhängig von der Pack-Reihenfolge; Alarme und Systemparameter werden zeitnah aktualisiert. Verworfene Messspitzen überschreiben keine Zellwerte oder Temperaturen. Easy Mode bleibt beim Speichern und Neustart aktiv. (#4, #10, #11, #13, #15, #28, #36, #38)
- **Zeit, Energie und Diagramme:** Gespeicherte NTP-Einstellungen gelten ab dem Start; die BMS-Uhr wartet nicht auf NTP. Tagesenergie wird auch über Mitternacht und Neustarts korrekt zugeordnet. Die Leistungshistorie unterstützt Werte über 32 kW; das Diagramm zeigt Werte auch vor der NTP-Synchronisierung und nutzt die Messzeit. Der Wechsel zwischen 48 h und 7 Tagen funktioniert auch bei fehlgeschlagenen Datenabrufen. Die Leistungsskala folgt den Messwerten; Zeit- und Energiebeschriftungen bleiben mobil lesbar. (#12, #17, #19, #21, #34, #37, #39, #40, #43, #46)
- **MQTT und Daten:** Wiederverbindungsversuche bei nicht erreichbarem Broker werden gedrosselt, MQTT-Client-IDs sind pro Gateway eindeutig und auch große Batteriesysteme senden vollständige Telemetrie. Discovery nutzt dieselbe Themenliste zum Publizieren und Löschen; beim Speichern anderer Einstellungen bleibt das MQTT-Passwort erhalten. `/data` maskiert Sonderzeichen in JSON-Strings korrekt. (#6, #14, #16, #23, #26, #44)
- **SD-Karte:** LilyGo-SD-Logging lässt sich aus den Werkseinstellungen aktivieren. Die Sammellöschung erfasst nur Firmware-Logs; die Oberfläche meldet Lade- und Löschfehler und erlaubt bei Ladefehlern einen neuen Versuch ohne Neuladen. (#25, #32, #42, #47)
- **Dokumentation:** Überarbeitete deutsch- und englischsprachige Anleitungen, Zubehörhinweise, Screenshots und Erläuterungen zu Dashboard-Warnungen und Timeouts. (#7–#9, #29, #33)

## Downloads

Die Release-Dateien enthalten den Arduino-Quellcode und die drei WLAN-Profile sowie zusammengeführte Flash-Images für LilyGo TCAN485, M5Stack COMMU und Waveshare ESP32-S3 (8 MB Flash). Die `*_merged.bin`-Dateien werden ab Offset `0x0` geflasht. Prüfsummen stehen in `SHA256SUMS`.

[Vollständiger Vergleich v2.03…v2.04](https://github.com/atomi23/Topband-BMS-to-CAN/compare/v2.03...v2.04)
