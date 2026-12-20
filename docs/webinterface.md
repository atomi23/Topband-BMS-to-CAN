# Webinterface und Einstellungen

**Deutsch** · [English](webinterface.en.md)

[← Dokumentationsübersicht](../README.md)

Auf dieser Seite: [Dashboard](#dashboard) · [Web-Login (optional)](#web-login-optional) · [Thermostat](#thermostat) · [Status-LED](#status-led) · [Sherlock und Dateimanager](#sherlock-und-dateimanager)

## Dashboard

Mit **DE** oder **EN** wechselst du zwischen Deutsch und Englisch. Das Dashboard teilt dem Browser die gewählte Seitensprache mit und übersetzt auch die Beschriftungen der aktiven Grenzwerte (**Laden** und **Entladen**). Der Sprachwechsel ändert keine Messwerte. Nach dem Neuladen ist wieder Deutsch aktiv.

Die Screenshots stammen aus einem älteren V2.03-Stand. Im aktuellen `main` heißt die Prozent-Kachel **LADESTAND**; **KAPAZITAET** zeigt weiterhin die Kapazität in Ah. Der Browser-Tab (`Topband V2.09`) und die Dashboard-Überschrift (`Topband V2.09 Master`) werden aus `FW_VERSION` gebildet.

Das Dashboard versucht alle zwei Sekunden, neue Daten über `/data` abzurufen. Solange eine Anfrage läuft, werden weitere Abfragen übersprungen. Ist die Antwort nach fünf Sekunden noch nicht vollständig eingegangen, bricht der Browser die Anfrage ab.

Bei einem Timeout oder einem anderen Fehler erscheint oben der Warnhinweis **Keine Live-Daten** mit orangefarbenem Rand. Die zuletzt angezeigten Messwerte und Statusanzeigen bleiben sichtbar, werden aber abgedimmt. **Veraltete Werte · Letzter Stand: HH:MM:SS** zeigt die Uhrzeit der letzten erfolgreichen Aktualisierung. Waren noch keine Daten verfügbar, steht dort stattdessen **Noch keine Messwerte empfangen.** Sobald die Abfrage wieder gelingt, verschwindet der Hinweis und die Anzeigen werden aktualisiert.

| Dashboard | BMS-Details |
|---|---|
| ![Dashboard](screenshots/v203_dashboard.png) | ![BMS-Zellen](screenshots/v203_bms_detail.png) |

| Einstellungen | Mobil |
|---|---|
| ![Einstellungen (MQTT-Daten ausgeblendet)](screenshots/v203_settings.png) | ![Mobilansicht](screenshots/v203_mobile.png) |

[WLAN, BMS-Anzahl und Zellanzahl beim ersten Start](installation.md#erster-start) · [MQTT und Home Assistant](mqtt.md)

## Web-Login (optional)

Im aktuellen `main` bietet das Webinterface (`MODE_SMART_WIFI`, alle vier `.ino`-Sketches) einen optionalen HTTP-Basic-Login. Standardmäßig ist der Login **deaktiviert** – ohne gespeichertes Passwort bleibt der Zugriff unverändert offen.

- **Einrichten:** Unter **Einstellungen & Tools → WEB-LOGIN (OPTIONAL)** im Feld **Neues Web-Passwort** ein Passwort (maximal 180 Bytes) eintragen und mit **SPEICHERN & NEUSTART** übernehmen. Der Benutzername lautet fest `admin`.
- **Beibehalten oder deaktivieren:** Bleibt das Passwortfeld beim Speichern leer, bleibt das bestehende Passwort erhalten. Mit **Passwort löschen und Login deaktivieren** wird das gespeicherte Passwort entfernt und der Login wieder ausgeschaltet. `/data` gibt das Passwort nie zurück; Änderungen sind nur per `POST` direkt aus dem Webinterface des Gateways möglich.
- **Geschützte Bereiche:** Bei aktivem Login erfordern alle 14 Dashboard- und Verwaltungsrouten eine Anmeldung (`/`, `/data`, `/save`, `/sim`, BMS-Service und AutoConfig unter `/svc/...`, Home-Assistant-Discovery unter `/ha/discovery/...` sowie Dateimanager und Raw Spy unter `/sd/...`). Auch Anfragen an das WiFiManager-Portal über das **Heim-WLAN (Station-Netzwerk)** – einschließlich WLAN-Einrichtung, Neustart, Zurücksetzen und OTA-Upload (`/u`, wird vor jedem Flash-Schreibvorgang abgelehnt) – sind geschützt.
- **Offener Setup-Hotspot:** Anfragen über den offenen Setup-Hotspot (`Victron-Gateway-Setup`) werden bewusst **nicht** abgefragt, damit das Passwort nicht über den offenen Access Point gesendet wird und Captive-Portal-Weiterleitungen weiter funktionieren.
- **Sicherheitshinweis:** HTTP Basic Auth überträgt Zugangsdaten über HTTP unverschlüsselt. Verwende den Web-Login daher nur in einem vertrauenswürdigen lokalen Netzwerk.

## Thermostat

Schützt LiFePO4-Zellen aktiv vor Frost-Ladung und Überhitzung.
- **Getrennte Limits:** Separate Temperaturen für **Laden** (z.B. >5°C) und **Entladen** (z.B. >-10°C) einstellbar.
- **Profi-Logik:** Wählbar im Menü:
  - **MAX SAFETY (Standard):** Sobald **ein einziger** Sensor die Grenze reißt (z.B. < 5°C), wird das Laden gestoppt.
  - **AVERAGE:** Der Durchschnittswert aller Sensoren wird genutzt (toleranter).

## Status-LED

- 🟣 **Lila:** Verbinde mit WLAN...
- 🔵 **Blau (Pulsierend):** Suche BMS / Scanner-Modus.
- 🟢 **Grün (Atmen):** Alles OK. System läuft.
- 🟡 **Gelb:** Warnung (Zell-Drift oder Limits erreicht).
- 🔴 **Rot (Blitz):** ALARM (Not-Aus / Schutzabschaltung).

## Sherlock und Dateimanager

- **Spy Mode:** Zeichnet unbekannte Rohdaten auf SD-Karte auf.
- **Web-Manager:** Logs & Dateien direkt im Browser herunterladen/löschen.
