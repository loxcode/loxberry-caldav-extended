# CalDAV Extended Service

LoxBerry-Plugin und HTTP-Service für Nextcloud/ICS-Kalenderdaten im
CalDAV4Lox-kompatiblen JSON-Format.

## Funktionen in Version 1.0.34

- Sicherheitslimits für Zeitraum, Kalendergröße, Timeouts und Worker.
- ICS-Abrufe folgen Redirects nur auf demselben Host und geben keine privaten
  URL-Tokens in API-Fehlern oder Logs aus.
- Bereits expandierte Kalendertermine werden nach Zeitraum gecacht; bei einem
  vorübergehenden Kalenderfehler bleibt der letzte erfolgreiche Stand aktiv.
- Atomisches Speichern mit privaten Dateirechten und CSRF-Schutz im Webfrontend.
- Neue Installationen sperren Dashboard und API, bis API-Zugangsdaten gesetzt
  oder der ungeschützte LAN-Zugriff ausdrücklich freigegeben wurde.
- Aktualisierte, geprüfte Python-Abhängigkeiten ohne bekannte CVEs.
- Erfordert LoxBerry 3.0 oder neuer und Python 3.9 oder neuer.

- Hilfe-&-Anleitung-Aktion nutzt in der Pluginseite denselben Button-Typ
  und dieselbe Button-Klasse wie die anderen Kopfaktionen.

- GitHub-Repository und Autoupdate-URLs auf
  `loxberry-caldav-extended` umgestellt.

- Technische Plugin-ID, Ordnername und Release-ZIP verwenden jetzt
  durchgehend `caldav_extended_service`.

- Plugin-Hilfeseite mit Zweck, Einrichtung, Matching, Loxone-Anbindung,
  Dashboard/Text-Endpunkten und Fehlersuche.

- Laufzeit-App normalisiert alte String-Konfigurationen fuer
  `match_fields` und `dashboard_options`, damit bestehende Installationen
  beim Dienststart und Matching nicht abbrechen.

- Matching-Konfiguration nutzt jetzt dieselbe einfache Formularstruktur wie die
  übrigen sichtbaren Basis-Einstellungen.
- Matching-Konfiguration nutzt normale Textfelder statt Checkboxen/Dropdowns,
  damit die Optionen unter LoxBerry-Styles sichtbar und bedienbar bleiben.
- Erkannte Kalender-Treffer können einzeln als Raum oder als Gruppe übernommen
  werden, unabhängig von der automatischen Einordnung.
- Erkannte Räume/Gruppen werden per serverseitigem Button übernommen und
  funktionieren auch ohne Browser-JavaScript.
- Matching-Einstellungen sind als erklärende, sichtbare Formularzeilen
  umgesetzt.
- Häufige `Alle...`-Vertipper wie `AllenOben`, `allen oben` oder `allem oben`
  werden wie `AlleOben` normalisiert.
- Dashboard liefert das Plugin-Logo als Favicon über `/favicon.svg` und
  `/favicon.ico` aus.
- Matching-Konfiguration nutzt eigene sichtbare Kontrollzeilen statt
  LoxBerry-empfindlicher Standard-Checkbox-Labels.
- Matching und erkannte Kalender-Vorschläge sind case-insensitive und
  tolerieren Leerzeichen/Sonderzeichen, z. B. `AlleOben` und `alle oben`.
- Klicks auf erkannte Räume/Gruppen prüfen vorhandene Konfigurationszeilen
  und legen nur fehlende Einträge neu an.
- Dashboard-Texte verwenden echte UTF-8-Umlaute statt ASCII-Umschreibungen.
- Flask/Gunicorn-Service für `/health`, `/` und `/caldav4lox_clone`
- LoxBerry-Plugin-Struktur mit Webfrontend
- Strukturierte Plugin-Konfiguration für Kalender, Räume, Gruppen, Matching,
  Dashboard, API-Auth und Service-Parameter
- Update-sicheres Backup/Restore der Nutzer-Konfiguration
- Neutrale Default-Konfiguration ohne Zugangsdaten
- Dynamische Räume mit Aliasen
- Räume werden nicht initial vorbefüllt; der ICS-Test schlägt erkannte Räume
  und Gruppen zur Übernahme vor
- Frei definierbare Gruppen
- Gruppen und Räume können direkt in festen Formularzeilen angelegt und
  vorhandene Einträge per Checkbox gelöscht werden
- Kompaktere Kalender-Konfiguration mit sauber platzierten Eingabefeldern
- Frische Installationen enthalten keine Beispielräume oder Beispielgruppen;
  alte automatisch erzeugte Beispiele werden beim Update gezielt bereinigt
- Raum-/Gruppen-Zeilen werden serverseitig hinzugefügt und gelöscht, damit die
  Bedienung auch ohne ausgeführtes Plugin-JavaScript funktioniert
- Konfigurierbarer Service-Port mit Healthcheck gegen fremde Dienste auf dem
  gleichen Port
- Zusätzliche API-Aliase `/caldav4lox_clone/` und `/caldav4lox`
- Stabiler Aktiv-Schalter im Kalenderkopf ohne LoxBerry-Checkbox-Überlagerung
- Ruhigeres Dashboard-Design ohne violette AI-SaaS-Optik, Emoji-Branding,
  Gradient-Buttons oder aufgeblasene Icon-Statistiken
- Dashboard-Branding nutzt das LoxBerry-Plugin-Icon sowie Titel
  `CalDAV Extended` mit Untertitel `by LOXCODE`
- Mehrere Kalender mit eigenen Zugangsdaten
- Konfigurierbare Matching-Felder (`summary`, `location`, `description`)
- Optionales Prefix-Matching für Titel wie `Raum1: Heizen`
- Optionale API-Basic-Auth
- TXT-Endpoints für einzelne Werte

## Lokaler Start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
CALDAV_CONFIG=config.yaml .venv/bin/python app.py
```

Test:

```bash
curl http://127.0.0.1:5000/health
curl "http://127.0.0.1:5000/caldav4lox_clone?fwdays=7&events=Raum1|Raum2"
```

## LoxBerry-ZIP bauen

```bash
python3 tools/build_loxberry_zip.py
```

Das ZIP wird nach `dist/` geschrieben.

## Konfigurationsformat

Die Pluginseite speichert `config.yaml` im LoxBerry-Config-Verzeichnis. Kalender,
Räume und Gruppen werden über Tabellen gepflegt; die YAML-Datei muss im
Normalfall nicht manuell bearbeitet werden. Bestehende Passwörter bleiben beim
Speichern erhalten, solange die Passwortfelder leer bleiben.
