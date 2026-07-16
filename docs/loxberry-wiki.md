# LoxBerry Wiki Draft: CalDAV Extended

Zielseite: https://wiki.loxberry.de/plugins/caldav_extended/start

Wiki-ID: `plugins:caldav_extended:start`

Nach LoxBerry-Wiki-Vorgabe wird für ein neues Plugin ein eigenes
Unterverzeichnis unter `plugins` angelegt. Für dieses Plugin ist das
Unterverzeichnis `caldav_extended` vorgesehen.

## Pluginübersicht-Datenfelder

Diese Werte müssen im Wiki unterhalb des Editorfensters in den
`pluginübersicht`-Datenfeldern gepflegt werden.

| Feld | Wert |
| --- | --- |
| Autor | LOXCODE |
| Logo | `plugins:caldav_extended:icon_128.png` |
| Status | STABLE |
| Version | 1.0.36 |
| Min. LB Version | 3.0.0 |
| Release Download | https://github.com/loxcode/loxberry-caldav-extended/releases/download/v1.0.36/caldav_extended_service-1.0.36.zip |
| Pre-Release Download |  |
| Beschreibung | CalDAV Extended stellt Nextcloud- und ICS-Kalender als Loxone-kompatiblen HTTP-Service bereit und erkennt Räume, Aliase und Gruppen aus Terminen. |
| Sprachen | DE |
| Diskussion | https://github.com/loxcode/loxberry-caldav-extended/issues |

Logo-Upload: `loxberry/icons/icon_128.png` in den Wiki-Namespace
`plugins:caldav_extended` hochladen und im Logo-Feld als
`plugins:caldav_extended:icon_128.png` auswählen.

## DokuWiki-Quelltext

```dokuwiki
====== CalDAV Extended ======

===== Kurzbeschreibung =====

CalDAV Extended ist ein LoxBerry-Plugin und HTTP-Service für Nextcloud- und ICS-Kalender. Es stellt Kalenderdaten in einem CalDAV4Lox-kompatiblen Format für Loxone bereit und erkennt Räume, Aliase und Gruppen aus Terminen.

===== Funktionen =====

  * Mehrere ICS- oder Nextcloud-Kalender konfigurieren
  * Kalender direkt in der Pluginseite testen
  * Erkannte Räume und Gruppen aus dem ICS-Test übernehmen
  * Räume, Aliase und Gruppen manuell pflegen
  * Fehlertolerantes Matching für Schreibweisen wie `AlleOben`, `alle oben` oder `AllenOben`
  * Konfigurierbare Suchfelder: Titel, Ort und Beschreibung
  * Loxone-kompatibler HTTP-Endpunkt
  * Text-Endpunkte für Einzelwerte
  * Dashboard mit Raumübersicht
  * Konfigurierbarer Service-Port
  * Update-sichere LoxBerry-Konfiguration
  * Automatische Updates über GitHub-Releases

===== Voraussetzungen =====

  * LoxBerry 3.0 oder neuer mit Python 3.10+
  * Erreichbare ICS- oder Nextcloud-Kalender-URL
  * Optional Kalender-Benutzer und App-Passwort, falls die Kalender-URL nicht bereits einen geheimen Token enthält
  * Freier Service-Port, Standard ist 5000

===== Installation =====

Das Plugin-ZIP herunterladen und über die LoxBerry-Pluginverwaltung installieren:

  * [[https://github.com/loxcode/loxberry-caldav-extended/releases/latest|Aktuelle Version]]
  * [[https://github.com/loxcode/loxberry-caldav-extended/releases/download/v1.0.36/caldav_extended_service-1.0.36.zip|Direktdownload 1.0.36]]

Nach der Installation ist die Pluginseite in der LoxBerry-Pluginverwaltung unter **CalDAV Extended** erreichbar.

===== Grundkonfiguration =====

  - Pluginseite **CalDAV Extended** öffnen
  - Kalender-URL eintragen
  - Optional Benutzer und Passwort oder App-Passwort eintragen
  - **ICS testen** ausführen
  - Erkannte Räume oder Gruppen übernehmen oder manuell anlegen
  - Matching-Felder prüfen
  - Speichern und Dienst neu starten
  - HTTP-Eingang-URL in Loxone Config verwenden

Die Nutzerkonfiguration bleibt bei Plugin-Updates erhalten. Frische Installationen enthalten keine Beispielräume oder Beispielgruppen.

===== Räume, Aliase und Gruppen =====

Räume sind die IDs, die später in der Loxone-Abfrage verwendet werden. Aliase helfen beim Erkennen von Terminen, wenn im Kalender andere Schreibweisen verwendet werden.

Beispiel:

^ Raum-ID ^ Anzeigename ^ Aliase ^
| `BadOG` | Bad OG | `Bad oben, Badezimmer OG` |

Gruppen fassen mehrere Räume zusammen. Beispiel:

^ Gruppe ^ Räume ^
| `AlleOben` | `BadOG, Schlafen, Kind1` |

Beim ICS-Test gefundene Begriffe können als Raum oder als Gruppe übernommen werden. Vor dem Anlegen prüft das Plugin, ob der Raum oder die Gruppe bereits existiert.

===== Matching =====

Im Bereich **Matching** wird eingestellt, in welchen Kalenderfeldern nach Raum-IDs, Anzeigenamen, Aliasen und Gruppen gesucht wird. Normalerweise reichen Titel und Ort. Die Beschreibung kann aktiviert werden, wenn Informationen nur dort stehen.

Unterstützte Suchfelder:

  * Titel
  * Ort
  * Beschreibung

Die Suche ist unabhängig von Groß-/Kleinschreibung und toleriert häufige Varianten mit Leerzeichen oder kleinen Tippfehlern.

===== Loxone-Anbindung =====

Beispiel für einen virtuellen HTTP-Eingang:

<code>
http://LOXBERRY:5000/caldav4lox_clone?fwdays=30&events=Raum1%7CRaum2
</code>

Gruppen können genauso wie Räume abgefragt werden:

<code>
http://LOXBERRY:5000/caldav4lox_clone?fwdays=30&events=AlleOben
</code>

Wenn API-Basic-Auth gesetzt ist, muss Loxone Benutzer und Passwort mitsenden.

===== Dashboard und Endpunkte =====

^ Endpoint ^ Zweck ^
| `/health` | Dienststatus |
| `/` | Dashboard |
| `/caldav4lox_clone` | CalDAV4Lox-kompatibler JSON-Endpunkt |
| `/caldav4lox` | Alias für den JSON-Endpunkt |

===== Automatische Updates =====

Das Plugin unterstützt automatische Updates über die LoxBerry-Pluginverwaltung. Die Release-Konfiguration liegt hier:

<code>
https://raw.githubusercontent.com/loxcode/loxberry-caldav-extended/main/loxberry/release.cfg
</code>

===== Sicherheit =====

  * Kalender-App-Passwörter statt Hauptpasswörter verwenden
  * Service nur im lokalen Netzwerk betreiben
  * API-Basic-Auth aktivieren, wenn andere Clients im Netzwerk Zugriff haben
  * Keine Kalender-URLs mit geheimen Tokens in Screenshots veröffentlichen

===== Hilfe und Fehleranalyse =====

Die Pluginseite enthält **Hilfe & Anleitung** mit Einrichtung, Loxone-Beispielen, Matching-Erklärung und typischen Fehlern. Für Fehlerberichte bitte ein Issue im GitHub-Repository anlegen:

[[https://github.com/loxcode/loxberry-caldav-extended/issues]]

===== Links =====

  * [[https://github.com/loxcode/loxberry-caldav-extended|GitHub Repository]]
  * [[https://github.com/loxcode/loxberry-caldav-extended/releases|Releases]]
```
