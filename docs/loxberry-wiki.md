# LoxBerry Wiki Draft: CalDAV Extended

Zielseite: https://wiki.loxberry.de/plugins/caldav_extended/start

Wiki-ID: `plugins:caldav_extended:start`

Nach LoxBerry-Wiki-Vorgabe wird fuer ein neues Plugin ein eigenes
Unterverzeichnis unter `plugins` angelegt. Fuer dieses Plugin ist das
Unterverzeichnis `caldav_extended` vorgesehen.

## Pluginuebersicht-Datenfelder

Diese Werte muessen im Wiki unterhalb des Editorfensters in den
`pluginuebersicht`-Datenfeldern gepflegt werden.

| Feld | Wert |
| --- | --- |
| Autor | LOXCODE |
| Logo | `plugins:caldav_extended:icon_128.png` |
| Status | STABLE |
| Version | 1.0.34 |
| Min. LB Version | 3.0.0 |
| Release Download | https://github.com/loxcode/loxberry-caldav-extended/releases/download/v1.0.34/caldav_extended_service-1.0.34.zip |
| Pre-Release Download |  |
| Beschreibung | CalDAV Extended stellt Nextcloud- und ICS-Kalender als Loxone-kompatiblen HTTP-Service bereit und erkennt Raeume, Aliase und Gruppen aus Terminen. |
| Sprachen | DE |
| Diskussion | https://github.com/loxcode/loxberry-caldav-extended/issues |

Logo-Upload: `loxberry/icons/icon_128.png` in den Wiki-Namespace
`plugins:caldav_extended` hochladen und im Logo-Feld als
`plugins:caldav_extended:icon_128.png` auswaehlen.

## DokuWiki-Quelltext

```dokuwiki
====== CalDAV Extended ======

===== Kurzbeschreibung =====

CalDAV Extended ist ein LoxBerry-Plugin und HTTP-Service fuer Nextcloud- und ICS-Kalender. Es stellt Kalenderdaten in einem CalDAV4Lox-kompatiblen Format fuer Loxone bereit und erkennt Raeume, Aliase und Gruppen aus Terminen.

===== Funktionen =====

  * Mehrere ICS- oder Nextcloud-Kalender konfigurieren
  * Kalender direkt in der Pluginseite testen
  * Erkannte Raeume und Gruppen aus dem ICS-Test uebernehmen
  * Raeume, Aliase und Gruppen manuell pflegen
  * Fehlertolerantes Matching fuer Schreibweisen wie `AlleOben`, `alle oben` oder `AllenOben`
  * Konfigurierbare Suchfelder: Titel, Ort und Beschreibung
  * Loxone-kompatibler HTTP-Endpunkt
  * Text-Endpunkte fuer Einzelwerte
  * Dashboard mit Raumuebersicht
  * Konfigurierbarer Service-Port
  * Update-sichere LoxBerry-Konfiguration
  * Automatische Updates ueber GitHub-Releases

===== Voraussetzungen =====

  * LoxBerry 3.0 oder neuer mit Python 3.9+
  * Erreichbare ICS- oder Nextcloud-Kalender-URL
  * Optional Kalender-Benutzer und App-Passwort, falls die Kalender-URL nicht bereits einen geheimen Token enthaelt
  * Freier Service-Port, Standard ist 5000

===== Installation =====

Das Plugin-ZIP herunterladen und ueber die LoxBerry-Pluginverwaltung installieren:

  * [[https://github.com/loxcode/loxberry-caldav-extended/releases/latest|Aktuelle Version]]
  * [[https://github.com/loxcode/loxberry-caldav-extended/releases/download/v1.0.34/caldav_extended_service-1.0.34.zip|Direktdownload 1.0.34]]

Nach der Installation ist die Pluginseite in der LoxBerry-Pluginverwaltung unter **CalDAV Extended** erreichbar.

===== Grundkonfiguration =====

  - Pluginseite **CalDAV Extended** oeffnen
  - Kalender-URL eintragen
  - Optional Benutzer und Passwort oder App-Passwort eintragen
  - **ICS testen** ausfuehren
  - Erkannte Raeume oder Gruppen uebernehmen oder manuell anlegen
  - Matching-Felder pruefen
  - Speichern und Dienst neu starten
  - HTTP-Eingang-URL in Loxone Config verwenden

Die Nutzerkonfiguration bleibt bei Plugin-Updates erhalten. Frische Installationen enthalten keine Beispielraeume oder Beispielgruppen.

===== Raeume, Aliase und Gruppen =====

Raeume sind die IDs, die spaeter in der Loxone-Abfrage verwendet werden. Aliase helfen beim Erkennen von Terminen, wenn im Kalender andere Schreibweisen verwendet werden.

Beispiel:

^ Raum-ID ^ Anzeigename ^ Aliase ^
| `BadOG` | Bad OG | `Bad oben, Badezimmer OG` |

Gruppen fassen mehrere Raeume zusammen. Beispiel:

^ Gruppe ^ Raeume ^
| `AlleOben` | `BadOG, Schlafen, Kind1` |

Beim ICS-Test gefundene Begriffe koennen als Raum oder als Gruppe uebernommen werden. Vor dem Anlegen prueft das Plugin, ob der Raum oder die Gruppe bereits existiert.

===== Matching =====

Im Bereich **Matching** wird eingestellt, in welchen Kalenderfeldern nach Raum-IDs, Anzeigenamen, Aliasen und Gruppen gesucht wird. Normalerweise reichen Titel und Ort. Die Beschreibung kann aktiviert werden, wenn Informationen nur dort stehen.

Unterstuetzte Suchfelder:

  * Titel
  * Ort
  * Beschreibung

Die Suche ist unabhaengig von Gross-/Kleinschreibung und toleriert haeufige Varianten mit Leerzeichen oder kleinen Tippfehlern.

===== Loxone-Anbindung =====

Beispiel fuer einen virtuellen HTTP-Eingang:

<code>
http://LOXBERRY:5000/caldav4lox_clone?fwdays=30&events=Raum1%7CRaum2
</code>

Gruppen koennen genauso wie Raeume abgefragt werden:

<code>
http://LOXBERRY:5000/caldav4lox_clone?fwdays=30&events=AlleOben
</code>

Wenn API-Basic-Auth gesetzt ist, muss Loxone Benutzer und Passwort mitsenden.

===== Dashboard und Endpunkte =====

^ Endpoint ^ Zweck ^
| `/health` | Dienststatus |
| `/` | Dashboard |
| `/caldav4lox_clone` | CalDAV4Lox-kompatibler JSON-Endpunkt |
| `/caldav4lox` | Alias fuer den JSON-Endpunkt |

===== Automatische Updates =====

Das Plugin unterstuetzt automatische Updates ueber die LoxBerry-Pluginverwaltung. Die Release-Konfiguration liegt hier:

<code>
https://raw.githubusercontent.com/loxcode/loxberry-caldav-extended/main/loxberry/release.cfg
</code>

===== Sicherheit =====

  * Kalender-App-Passwoerter statt Hauptpasswoerter verwenden
  * Service nur im lokalen Netzwerk betreiben
  * API-Basic-Auth aktivieren, wenn andere Clients im Netzwerk Zugriff haben
  * Keine Kalender-URLs mit geheimen Tokens in Screenshots veroeffentlichen

===== Hilfe und Fehleranalyse =====

Die Pluginseite enthaelt **Hilfe & Anleitung** mit Einrichtung, Loxone-Beispielen, Matching-Erklaerung und typischen Fehlern. Fuer Fehlerberichte bitte ein Issue im GitHub-Repository anlegen:

[[https://github.com/loxcode/loxberry-caldav-extended/issues]]

===== Links =====

  * [[https://github.com/loxcode/loxberry-caldav-extended|GitHub Repository]]
  * [[https://github.com/loxcode/loxberry-caldav-extended/releases|Releases]]
```
