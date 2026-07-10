<?php
// CalDAV Extended - Hilfeseite
@include_once "loxberry_system.php";
@include_once "loxberry_web.php";

if (!headers_sent()) {
    header('Content-Type: text/html; charset=utf-8');
}

if (class_exists('LBWeb')) {
    LBWeb::lbheader('CalDAV Extended Hilfe', 'https://github.com/loxcode', '', true);
}
?>
<style>
.ces-help-page{max-width:980px;margin:0 auto;padding:16px;color:#1f2933;line-height:1.45;}
.ces-help-page h2{margin:0 0 4px;font-size:28px;line-height:1.2;}
.ces-help-page h3{margin:24px 0 8px;font-size:18px;}
.ces-help-page p{margin:8px 0;max-width:78ch;}
.ces-help-page ul,.ces-help-page ol{margin:8px 0 12px 22px;padding:0;max-width:82ch;}
.ces-help-page li{margin:5px 0;}
.ces-help-page code{background:#f4f6f8;border:1px solid #d8dde3;border-radius:3px;padding:1px 4px;}
.ces-help-page pre{background:#f8fafc;border:1px solid #d8dde3;border-radius:4px;padding:10px;overflow:auto;}
.ces-help-page table{width:100%;border-collapse:collapse;margin:8px 0 14px;}
.ces-help-page th,.ces-help-page td{border-bottom:1px solid #e5e9ee;padding:8px 6px;text-align:left;vertical-align:top;}
.ces-help-page th{background:#f4f6f8;color:#39424e;}
.ces-help-lead{color:#4b5563;}
.ces-help-actions{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 18px;}
.ces-help-btn{display:inline-block;border:1px solid #9aa6b2;border-radius:4px;background:#fff;color:#111!important;text-decoration:none!important;padding:8px 12px;font-weight:bold;}
.ces-help-note{background:#f7fbf5;border:1px solid #cfe1c8;border-radius:4px;padding:10px 12px;margin:12px 0;max-width:82ch;}
@media (max-width:720px){.ces-help-page{padding:10px}.ces-help-page table{font-size:13px}}
</style>

<div class="ces-help-page">
  <div class="ces-help-actions">
    <a class="ces-help-btn" href="index.php">Zur Konfiguration</a>
  </div>

  <h2>CalDAV Extended <small style="font-weight:normal;color:#667085;">by LOXCODE</small></h2>
  <p class="ces-help-lead">Dieses Plugin liest Nextcloud- oder ICS-Kalender und stellt daraus Loxone-kompatible HTTP-Daten bereit. Loxone kann damit Räume nach Kalenderterminen heizen, sperren oder anderweitig steuern.</p>

  <h3>Wofür ist das Plugin gedacht?</h3>
  <ul>
    <li>Kalendertermine in ein Format umwandeln, das CalDAV4Lox-ähnlich von Loxone gelesen werden kann.</li>
    <li>Räume, Aliase und Gruppen aus Kalendertexten erkennen.</li>
    <li>Für Loxone eine feste HTTP-Eingang-URL erzeugen.</li>
    <li>Optional einzelne Werte als Text-Endpunkte bereitstellen, zum Beispiel ob ein Raum gerade aktiv ist.</li>
  </ul>
  <p>Das Plugin ist kein Kalendereditor. Termine werden weiterhin in Nextcloud oder im ursprünglichen Kalender gepflegt.</p>

  <h3>Einrichtung in Reihenfolge</h3>
  <ol>
    <li>ICS- oder Nextcloud-Kalender-URL eintragen. Benutzer und Passwort nur setzen, wenn die URL keinen privaten Token enthält.</li>
    <li><strong>ICS testen</strong> klicken. Der Test lädt Termine und zeigt erkannte Räume, Gruppen und freie Bezeichnungen an.</li>
    <li>Erkannte Treffer als <strong>Raum</strong> oder <strong>Gruppe</strong> übernehmen oder manuell eigene Zeilen anlegen.</li>
    <li>Matching prüfen. Normalerweise reichen die Suchfelder <code>Titel, Ort</code>.</li>
    <li><strong>Speichern &amp; neu starten</strong> klicken.</li>
    <li>Die HTTP-Eingang-URL aus dem Bereich <strong>Loxone</strong> kopieren und in Loxone Config verwenden.</li>
  </ol>

  <h3>Kalender</h3>
  <table>
    <thead><tr><th>Feld</th><th>Bedeutung</th></tr></thead>
    <tbody>
      <tr><td>Kalendername</td><td>Freier Name für die Anzeige und Fehlersuche.</td></tr>
      <tr><td>ICS-Adresse</td><td>URL zum Kalenderfeed. Bei Nextcloud funktioniert eine private ICS-URL oder eine DAV-Kalender-URL mit Zugangsdaten.</td></tr>
      <tr><td>Benutzername / Passwort</td><td>Nur nötig, wenn die URL nicht bereits über einen geheimen Link berechtigt ist.</td></tr>
      <tr><td>Timeout</td><td>Maximale Wartezeit beim Abruf des Kalenders.</td></tr>
    </tbody>
  </table>

  <h3>Räume, Aliase und Gruppen</h3>
  <p>Räume werden nicht automatisch vorbefüllt. Nach dem ICS-Test kannst du erkannte Begriffe übernehmen.</p>
  <ul>
    <li><strong>Raum-ID:</strong> Technischer Name, der in der Loxone-URL und in Gruppen verwendet wird, zum Beispiel <code>BadOG</code> oder <code>Raum4</code>.</li>
    <li><strong>Anzeigename:</strong> Lesbarer Name im Dashboard.</li>
    <li><strong>Aliase:</strong> Weitere Begriffe, die im Kalender vorkommen können, zum Beispiel <code>Bad OG, Badezimmer oben</code>.</li>
    <li><strong>Gruppen:</strong> Fassen mehrere Raum-IDs zusammen, zum Beispiel <code>AlleOben = Raum7, Raum8, Raum9</code>.</li>
  </ul>

  <h3>Matching</h3>
  <p>Matching legt fest, wo das Plugin im Termin nach Raum-IDs, Anzeigenamen, Aliasen und Gruppen sucht.</p>
  <table>
    <thead><tr><th>Einstellung</th><th>Empfehlung</th></tr></thead>
    <tbody>
      <tr><td>Suchfelder</td><td><code>Titel, Ort</code> ist der Normalfall. <code>Beschreibung</code> nur ergänzen, wenn deine Raumbezeichnungen dort stehen.</td></tr>
      <tr><td>Prefixe erkennen</td><td><code>ja</code>, wenn Termine wie <code>Raum1: Heizen</code> oder <code>AlleOben - Warm</code> verwendet werden.</td></tr>
    </tbody>
  </table>
  <p>Groß-/Kleinschreibung, Leerzeichen und häufige Schreibvarianten wie <code>AlleOben</code>, <code>alle oben</code> oder <code>AllenOben</code> werden tolerant behandelt.</p>

  <h3>Loxone anbinden</h3>
  <p>Die Pluginseite zeigt im Bereich <strong>Loxone</strong> die passende HTTP-Eingang-URL. Beispiel:</p>
  <pre>http://LOXBERRY:5000/caldav4lox_clone?fwdays=30&amp;events=Raum1%7CRaum2</pre>
  <p>Wenn API-Basic-Auth gesetzt ist, muss in Loxone der API-Benutzer und das echte API-Passwort verwendet werden.</p>

  <h3>Dashboard und Text-Endpunkte</h3>
  <ul>
    <li>Das Dashboard zeigt geplante und aktive Termine pro Raum.</li>
    <li><code>/health</code> zeigt, ob der Dienst läuft und wie viele Kalender/Räume geladen sind.</li>
    <li><code>/txt/&lt;Raum-ID&gt;/active</code> liefert einzelne Werte als Text, zum Beispiel <code>1</code> für aktiv und <code>0</code> für inaktiv.</li>
  </ul>

  <h3>Fehlersuche</h3>
  <table>
    <thead><tr><th>Problem</th><th>Prüfen</th></tr></thead>
    <tbody>
      <tr><td>ICS-Test findet keine Termine</td><td>URL, Zugangsdaten, Kalenderfreigabe und Timeout prüfen.</td></tr>
      <tr><td>Räume werden nicht erkannt</td><td>Stehen Raum-ID, Anzeigename, Alias oder Gruppe im ausgewählten Suchfeld?</td></tr>
      <tr><td>Loxone bekommt 404 oder keine Daten</td><td>Service-Port, Pfad <code>/caldav4lox_clone</code> und die Events-Liste prüfen.</td></tr>
      <tr><td>Dienst startet nicht</td><td>Port-Konflikt prüfen. Wenn <code>5000</code> belegt ist, einen anderen Service-Port setzen und speichern.</td></tr>
      <tr><td>Passwort wirkt verloren</td><td>Gespeicherte Passwörter bleiben erhalten, wenn das Passwortfeld beim Speichern leer bleibt.</td></tr>
    </tbody>
  </table>

  <div class="ces-help-note">
    <strong>Update-Verhalten:</strong> Die Nutzer-Konfiguration liegt im LoxBerry-Config-Verzeichnis und wird beim Plugin-Update gesichert und wiederhergestellt.
  </div>
  <div class="ces-help-note">
    <strong>Sicherheit und Last:</strong> Kalender werden nur über HTTP(S) geladen, Redirects bleiben auf demselben Host und private URL-Tokens erscheinen nicht in Fehlermeldungen. Abfragezeitraum, Downloadgröße und Worker sind begrenzt. Neue Installationen benötigen API-Zugangsdaten; ungeschützter Zugriff muss ausdrücklich freigegeben werden.
  </div>
</div>
<?php
if (class_exists('LBWeb')) {
    LBWeb::lbfooter();
}
?>
