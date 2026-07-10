import os
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from build_loxberry_zip import build_zip, plugin_version
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "loxberry" / "bin"))
from config_tool import (
    comparable_key,
    detect_calendar_labels,
    detected_as_lists,
    load_config,
    merge_defaults,
    remove_generated_examples,
    save_config,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestLoxBerryZip(unittest.TestCase):
    def test_build_is_reproducible(self):
        first = build_zip().read_bytes()
        second = build_zip().read_bytes()
        self.assertEqual(first, second)

    def test_config_values_are_clamped_to_safe_limits(self):
        cfg = merge_defaults({"service": {
            "port": 99999,
            "cache_ttl_seconds": 0,
            "dashboard_fwdays": 999999,
            "dashboard_refresh_seconds": 1,
            "gunicorn_workers": 999,
            "max_ics_bytes": 1,
        }})
        service = cfg["service"]
        self.assertEqual(service["port"], 65535)
        self.assertEqual(service["cache_ttl_seconds"], 5)
        self.assertEqual(service["dashboard_fwdays"], 366)
        self.assertEqual(service["dashboard_refresh_seconds"], 10)
        self.assertEqual(service["gunicorn_workers"], 2)
        self.assertEqual(service["max_ics_bytes"], 65536)

    def test_config_is_written_atomically_with_private_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "config.yaml"
            save_config(path, {"service": {"timezone": "Europe/Berlin"}})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertFalse(list(path.parent.glob(".config.*")))

    def test_invalid_timezone_is_rejected_on_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "config.yaml"
            with self.assertRaises(ValueError):
                save_config(path, {"service": {"timezone": "Mars/Olympus"}})

    def test_zip_contains_plugin_structure_and_app(self):
        path = build_zip()
        self.assertRegex(path.name, r"^caldav_extended_service-\d+\.\d+\.\d+\.zip$")
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
        for required in (
            "plugin.cfg",
            "release.cfg",
            "dpkg/apt",
            "daemon/daemon.sh",
            "bin/app.py",
            "bin/restart.sh",
            "bin/config.default.yaml",
            "bin/config_tool.py",
            "bin/requirements.txt",
            "postinstall.sh",
            "preupgrade.sh",
            "postupgrade.sh",
            "icons/icon.svg",
            "icons/icon_64.png",
            "icons/icon_128.png",
            "icons/icon_256.png",
            "icons/icon_512.png",
            "webfrontend/htmlauth/index.php",
            "webfrontend/htmlauth/help.php",
        ):
            self.assertIn(required, names, f"{required} fehlt im ZIP")

    def test_zip_ships_no_config_folder(self):
        path = build_zip()
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
        self.assertFalse([n for n in names if n.startswith("config/")])
        self.assertFalse([n for n in names if "__pycache__" in n or n.endswith(".pyc")])

    def test_default_config_contains_no_private_calendar_credentials(self):
        text = (ROOT / "loxberry" / "bin" / "config.default.yaml").read_text(
            encoding="utf-8")
        self.assertNotIn("cloud.herzfabrik.de", text)
        self.assertNotIn("Loxone2025", text)
        self.assertIn('ics_url: ""', text)
        self.assertIn('password: ""', text)
        self.assertIn("calendars:", text)
        self.assertIn("rooms: {}", text)
        self.assertIn("groups: {}", text)
        self.assertNotIn("Raum 1", text)
        self.assertNotIn("AlleOben", text)
        self.assertIn("match_fields:", text)
        self.assertIn("allow_unauthenticated: false", text)
        self.assertIn("max_ics_bytes: 5242880", text)

    def test_webfrontend_exposes_configuration_fields(self):
        text = (ROOT / "loxberry" / "webfrontend" / "htmlauth" / "index.php").read_text(
            encoding="utf-8")
        for marker in (
            'id="calendar-list"',
            'ces-calendar-card',
            'ces-active-input',
            'ces-checkmark',
            'Kalender konfigurieren',
            'Kalendername',
            'ICS-Adresse',
            'id="room-table"',
            'id="group-table"',
            'name="calendars[',
            'name="rooms[',
            'name="groups[',
            'name="match_fields_text"',
            'name="use_prefixes_text"',
            'id="match-fields-text"',
            'id="use-prefixes-text"',
            'id="matching-table"',
            # Matching-Werte werden vor der HTML-Ausgabe berechnet, damit ein
            # Fehler die Seite nicht mehr mitten im Markup abbrechen kann.
            'value="<?php echo h($match_fields_value); ?>"',
            'value="<?php echo h($use_prefixes_value); ?>"',
            'catch (Throwable $e)',
            'ces-candidate-list',
            'als Raum',
            'als Gruppe',
            'Prefixe erkennen',
            'detected_json',
            'value="take_room:',
            'value="take_group:',
            'name="api_user"',
            'name="api_pass"',
            'name="dashboard_options"',
            'Service-Port',
            'anderer Dienst auf Port',
            'Wenn Port 5000 belegt ist',
            'Kalender hinzufügen',
            'Raum hinzufügen',
            'Gruppe hinzufügen',
            'value="delete_room:',
            'value="delete_group:',
            'Weiteren Raum hinzufügen',
            'Weitere Gruppe hinzufügen',
            'Aus Kalender erkannt',
            'comparableKey',
            'findExistingRoomRow',
            'findExistingGroupRow',
            'ensureRemoveButton',
            'ces-row-highlight',
            'URL kopieren',
            'TXT-Endpoints',
            'onclick="window.location.href=\'help.php\'"',
            'Hilfe &amp; Anleitung',
            'name="csrf_token"',
            'name="allow_unauthenticated"',
            'name="max_ics_mb"',
        ):
            self.assertIn(marker, text)

    def test_webfrontend_ships_help_page(self):
        text = (ROOT / "loxberry" / "webfrontend" / "htmlauth" / "help.php").read_text(
            encoding="utf-8")
        for marker in (
            "Wofür ist das Plugin gedacht?",
            "Einrichtung in Reihenfolge",
            "Räume, Aliase und Gruppen",
            "Matching",
            "Loxone anbinden",
            "Fehlersuche",
        ):
            self.assertIn(marker, text)

    def test_webfrontend_renders_default_calendar_card(self):
        if shutil.which("php") is None:
            self.skipTest("php is not available")
        env = os.environ.copy()
        env["REQUEST_METHOD"] = "GET"
        result = subprocess.run(
            ["php", str(ROOT / "loxberry" / "webfrontend" / "htmlauth" / "index.php")],
            cwd=str(ROOT), env=env, check=True, capture_output=True, text=True)
        self.assertIn("Kalender 1", result.stdout)
        self.assertIn('name="calendars[0][name]"', result.stdout)
        self.assertIn('name="calendars[0][ics_url]"', result.stdout)
        self.assertIn("Suchfelder", result.stdout)
        self.assertIn("Prefixe erkennen", result.stdout)
        self.assertIn('id="match-fields-text" type="text"', result.stdout)
        self.assertIn('id="use-prefixes-text" type="text"', result.stdout)
        # Matching muss als Tabelle wie Räume/Gruppen gerendert werden,
        # nicht als Formgrid (wird im LoxBerry-Theme nicht angezeigt).
        matching = result.stdout.split("<h3>Matching</h3>", 1)[1].split("</table>", 1)[0]
        self.assertIn('<table class="ces-table" id="matching-table">', matching)
        self.assertIn('name="match_fields_text"', matching)
        self.assertIn('name="use_prefixes_text"', matching)
        self.assertNotIn("ces-formgrid", matching)

    def test_webfrontend_matching_survives_string_match_fields(self):
        # Regression: in_array() auf einem String ist unter PHP 8 ein fataler
        # TypeError und bricht die Seite genau nach dem Label "Suchfelder" ab.
        if shutil.which("php") is None:
            self.skipTest("php is not available")
        code = (
            '$_SERVER["REQUEST_METHOD"] = "GET";'
            'chdir(' + json.dumps(str(ROOT)) + ');'
            'include ' + json.dumps(str(ROOT / "loxberry" / "webfrontend" / "htmlauth" / "index.php")) + ';'
            'echo "\\n---direct---\\n";'
            'echo match_fields_text(array("parsing" => array('
            '"match_fields" => "summary, location")));'
        )
        result = subprocess.run(
            ["php", "-r", code], cwd=str(ROOT),
            check=True, capture_output=True, text=True)
        self.assertIn("TXT-Endpoints", result.stdout)
        self.assertIn("Titel, Ort", result.stdout.split("---direct---", 1)[1])
        self.assertIn("Kalender hinzufügen", result.stdout)
        self.assertIn('name="rooms[new_room_1][id]"', result.stdout)
        self.assertIn('name="rooms[new_room_1][aliases]"', result.stdout)
        self.assertNotIn('value="Raum1"', result.stdout)
        self.assertIn("Noch keine Räume gespeichert", result.stdout)
        self.assertIn("Raum hinzufügen", result.stdout)
        self.assertIn('name="groups[new_group_1][name]"', result.stdout)
        self.assertIn('name="groups[new_group_1][rooms]"', result.stdout)
        self.assertIn("Gruppe hinzufügen", result.stdout)

    def test_app_exposes_loxone_routes_and_service_health_marker(self):
        text = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn('SERVICE_NAME = "caldav_extended_service"', text)
        self.assertIn('"service": SERVICE_NAME', text)
        self.assertIn('"version": APP_VERSION', text)
        self.assertIn('@app.route("/caldav4lox_clone", methods=["GET"])', text)
        self.assertIn('@app.route("/caldav4lox_clone/", methods=["GET"])', text)
        self.assertIn('@app.route("/caldav4lox", methods=["GET"])', text)
        self.assertIn('@app.route("/favicon.svg", methods=["GET"])', text)
        self.assertIn('@app.route("/favicon.ico", methods=["GET"])', text)
        self.assertIn("DASHBOARD_ICON_SVG", text)
        self.assertIn('request.path in ("/health", "/favicon.svg", "/favicon.ico")', text)

    def test_dashboard_template_avoids_generic_ai_saas_visuals(self):
        text = (ROOT / "app.py").read_text(encoding="utf-8")
        dashboard = text.split('DASHBOARD_HTML = """', 1)[1].split('"""', 1)[0]
        self.assertIn("brand-mark", dashboard)
        self.assertIn("overview", dashboard)
        self.assertIn("CalDAV Extended", dashboard)
        self.assertIn("by LOXCODE", dashboard)
        self.assertIn('fill="#69c350"', dashboard)
        self.assertIn('rel="icon"', dashboard)
        self.assertIn('href="/favicon.svg"', dashboard)
        self.assertIn('href="/favicon.ico"', dashboard)
        for expected in (
            "Raumübersicht",
            "Nächste",
            "Räume",
            "gewählten",
            "Schließen",
        ):
            self.assertIn(expected, dashboard)
        for unwanted in (
            "Plus Jakarta",
            "linear-gradient",
            "purple",
            "logo-icon",
            "stat-icon",
            "Smart Home",
            "Heizplan fuer Loxone",
            "🔥",
            "🏠",
            "#6366f1",
            "#8b5cf6",
            "Raumuebersicht",
            "Naechste",
            "Raeume",
            "Raeumen",
            "gewaehlten",
            "Schliessen",
        ):
            self.assertNotIn(unwanted, dashboard)

    def test_restart_script_rejects_foreign_service_on_configured_port(self):
        text = (ROOT / "loxberry" / "bin" / "restart.sh").read_text(encoding="utf-8")
        self.assertIn('data.get("service") != "caldav_extended_service"', text)
        self.assertIn("anderer Dienst", text)
        self.assertIn("Port bereits durch Docker", text)

    def _render_php_post(self, post):
        if shutil.which("php") is None:
            self.skipTest("php is not available")
        code = (
            '$_SERVER["REQUEST_METHOD"] = "POST";'
            '$_POST = json_decode(stream_get_contents(STDIN), true);'
            'chdir(' + json.dumps(str(ROOT)) + ');'
            'include ' + json.dumps(str(ROOT / "loxberry" / "webfrontend" / "htmlauth" / "index.php")) + ';'
        )
        return subprocess.run(
            ["php", "-r", code],
            input=json.dumps(post),
            cwd=str(ROOT),
            check=True,
            capture_output=True,
            text=True).stdout

    def test_webfrontend_add_group_action_is_server_rendered(self):
        out = self._render_php_post({
            "action": "add_group",
            "room_blank_count": "3",
            "group_blank_count": "3",
        })
        self.assertIn('name="groups[new_group_4][name]"', out)
        self.assertIn("Weitere Gruppenzeile hinzugefügt", out)

    def test_webfrontend_actions_are_not_blocked_by_native_validation(self):
        page = (ROOT / "loxberry" / "webfrontend" / "htmlauth" / "index.php").read_text(
            encoding="utf-8")
        self.assertIn('<form method="post" action="index.php" novalidate>', page)
        self.assertIn('name="max_ics_mb" min="0.0625" max="50" step="any"', page)

    def test_webfrontend_detected_room_button_is_server_rendered(self):
        detected = {
            "rooms": [{"name": "Raum4", "count": 55}],
            "groups": [{"name": "AlleOben", "count": 59}],
            "labels": [],
        }
        out = self._render_php_post({
            "action": "take_room:Raum4",
            "room_blank_count": "3",
            "group_blank_count": "3",
            "detected_json": json.dumps(detected),
        })
        self.assertIn('value="take_room:Raum4"', out)
        self.assertIn("Raum &quot;Raum4&quot; wurde in die Liste übernommen", out)
        self.assertIn('value="Raum4"', out)

    def test_webfrontend_detected_group_button_is_server_rendered(self):
        detected = {
            "rooms": [],
            "groups": [{"name": "AlleOben", "count": 59}],
            "labels": [],
        }
        out = self._render_php_post({
            "action": "take_group:AlleOben",
            "room_blank_count": "3",
            "group_blank_count": "3",
            "detected_json": json.dumps(detected),
            "rooms": {
                "0": {"id": "Raum7", "name": "Raum 7", "aliases": ""},
                "1": {"id": "Raum8", "name": "Raum 8", "aliases": ""},
            },
        })
        self.assertIn('value="take_group:AlleOben"', out)
        self.assertIn("Gruppe &quot;AlleOben&quot; wurde in die Liste übernommen", out)
        self.assertIn('value="AlleOben"', out)
        self.assertIn('value="Raum7, Raum8"', out)

    def test_webfrontend_detected_room_candidate_can_be_added_as_group(self):
        detected = {
            "rooms": [{"name": "Bibelkreis", "count": 2}],
            "groups": [],
            "labels": [],
        }
        out = self._render_php_post({
            "action": "take_group:Bibelkreis",
            "room_blank_count": "3",
            "group_blank_count": "3",
            "detected_json": json.dumps(detected),
        })
        self.assertIn('value="take_room:Bibelkreis"', out)
        self.assertIn('value="take_group:Bibelkreis"', out)
        self.assertIn("Gruppe &quot;Bibelkreis&quot; wurde in die Liste übernommen", out)
        self.assertIn('value="Bibelkreis"', out)

    def test_webfrontend_delete_room_action_removes_row_from_render(self):
        out = self._render_php_post({
            "action": "delete_room:0",
            "room_blank_count": "3",
            "group_blank_count": "3",
            "rooms": {
                "0": {
                    "id": "Technik",
                    "name": "Technikraum",
                    "aliases": "Server",
                },
            },
        })
        self.assertIn("Raum aus der Ansicht entfernt", out)
        self.assertNotIn('value="Technik"', out)
        self.assertNotIn('value="Technikraum"', out)

    def test_generated_example_rooms_and_groups_are_removed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = pathlib.Path(tmp) / "config.yaml"
            rooms = {
                f"Raum{i}": {
                    "name": f"Raum {i}",
                    "aliases": ["Wohnzimmer", "Living"],
                }
                for i in range(1, 13)
            }
            rooms["Technik"] = {"name": "Technikraum", "aliases": ["Server"]}
            cfg = {
                "service": {"port": 5000},
                "calendar": {
                    "ics_url": "https://example.invalid/private.ics",
                    "username": "user",
                    "password": "secret",
                },
                "calendars": [{
                    "name": "Privat",
                    "enabled": True,
                    "ics_url": "https://example.invalid/private.ics",
                    "username": "user",
                    "password": "secret",
                }],
                "rooms": rooms,
                "groups": {
                    "Alle": [f"Raum{i}" for i in range(1, 13)],
                    "AlleOben": [f"Raum{i}" for i in range(7, 13)],
                    "AlleUnten": [f"Raum{i}" for i in range(1, 7)],
                    "Manuell": ["Technik"],
                },
            }
            save_config(config_path, cfg)

            self.assertTrue(remove_generated_examples(config_path))
            cleaned = load_config(config_path)
            self.assertEqual({"Technik"}, set(cleaned["rooms"].keys()))
            self.assertEqual({"Manuell"}, set(cleaned["groups"].keys()))
            self.assertEqual(["Technik"], cleaned["groups"]["Manuell"])
            self.assertEqual("secret", cleaned["calendars"][0]["password"])

    def test_edited_rooms_are_not_removed_as_generated_examples(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = pathlib.Path(tmp) / "config.yaml"
            cfg = {
                "rooms": {
                    "Raum1": {
                        "name": "Raum 1",
                        "aliases": ["Bad"],
                    },
                },
                "groups": {
                    "Alle": ["Raum1"],
                },
            }
            save_config(config_path, cfg)

            self.assertFalse(remove_generated_examples(config_path))
            cleaned = load_config(config_path)
            self.assertIn("Raum1", cleaned["rooms"])
            self.assertIn("Alle", cleaned["groups"])

    def test_calendar_label_detection_finds_rooms_and_groups(self):
        ics = (
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VEVENT\r\n"
            "SUMMARY:Raum1 Raum2\r\n"
            "LOCATION:Bad OG\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "SUMMARY:AlleOben\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "SUMMARY:alle oben\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "SUMMARY:AllenOben\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "SUMMARY:allen oben\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "SUMMARY:Raum 3\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "SUMMARY:raum3\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        detected = detected_as_lists(detect_calendar_labels(ics))
        room_names = {item["name"] for item in detected["rooms"]}
        group_names = {item["name"] for item in detected["groups"]}
        label_names = {item["name"] for item in detected["labels"]}
        room_counts = {item["name"]: item["count"] for item in detected["rooms"]}
        group_counts = {item["name"]: item["count"] for item in detected["groups"]}
        self.assertIn("Raum1", room_names)
        self.assertIn("Raum2", room_names)
        self.assertIn("Raum3", room_names)
        self.assertEqual(2, room_counts["Raum3"])
        self.assertIn("AlleOben", group_names)
        self.assertEqual(4, group_counts["AlleOben"])
        self.assertNotIn("alle oben", group_names)
        self.assertNotIn("AllenOben", group_names)
        self.assertIn("Bad OG", label_names)

    def test_comparable_key_ignores_case_spacing_and_accents(self):
        self.assertEqual(comparable_key("AlleOben"), comparable_key("alle oben"))
        self.assertEqual(comparable_key("AlleOben"), comparable_key("AllenOben"))
        self.assertEqual(comparable_key("AlleOben"), comparable_key("allen oben"))
        self.assertEqual(comparable_key("AlleOben"), comparable_key("allle oben"))
        self.assertEqual(comparable_key("Raum 3"), comparable_key("raum3"))
        self.assertEqual(comparable_key("Küche"), comparable_key("kuche"))

    def test_app_normalizes_string_based_runtime_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = pathlib.Path(tmp) / "config.yaml"
            config_path.write_text(
                "\n".join((
                    "service:",
                    "  timezone: Europe/Berlin",
                    "  dashboard_options: \"7,14,30\"",
                    "calendar:",
                    "  ics_url: \"\"",
                    "rooms:",
                    "  Raum1:",
                    "    name: Raum 1",
                    "    aliases: []",
                    "groups: {}",
                    "parsing:",
                    "  match_fields: \"summary, location\"",
                )),
                encoding="utf-8",
            )
            code = (
                "import app; "
                "print(app.DASHBOARD_OPTIONS); "
                "print(app.MATCH_FIELDS); "
                "print(app.extract_targets({'summary': 'Raum1', 'location': ''}))"
            )
            python = ROOT / ".venv" / "bin" / "python"
            result = subprocess.run(
                [str(python if python.exists() else sys.executable), "-c", code],
                cwd=str(ROOT),
                env={**os.environ, "CALDAV_CONFIG": str(config_path)},
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("[7, 14, 30]", result.stdout)
            self.assertIn("['summary', 'location']", result.stdout)
            self.assertIn("['Raum1']", result.stdout)

    def test_calendar_password_survives_rename_when_left_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = pathlib.Path(tmp) / "config.yaml"
            original = {
                "service": {},
                "calendars": [{
                    "name": "Privat",
                    "enabled": True,
                    "ics_url": "https://example.invalid/private.ics",
                    "username": "user",
                    "password": "secret",
                    "timeout_seconds": 30,
                }],
            }
            save_config(config_path, original)
            payload = {
                "service": {},
                "calendars": [{
                    "name": "Familie",
                    "old_name": "Privat",
                    "enabled": True,
                    "ics_url": "https://example.invalid/private.ics",
                    "username": "user",
                    "password": "******",
                    "timeout_seconds": 30,
                }],
            }
            saved = save_config(config_path, payload)
            self.assertEqual("Familie", saved["calendars"][0]["name"])
            self.assertEqual("secret", saved["calendars"][0]["password"])

    def _run_hook(self, name, lbhome, temp_path, folder="caldav_extended_service"):
        env = os.environ.copy()
        env.update({
            "LBHOMEDIR": str(lbhome),
            "LBPCONFIG": str(lbhome / "config" / "plugins"),
            "LBPBIN": str(lbhome / "bin" / "plugins"),
            "LBPDATA": str(lbhome / "data" / "plugins"),
            "CALDAV_SKIP_PIP_INSTALL": "1",
        })
        return subprocess.run(
            ["bash", str(ROOT / "loxberry" / name),
             "installtmp", "caldav_extended_service", folder, plugin_version(),
             str(lbhome), str(temp_path)],
            cwd=str(ROOT), env=env, check=True,
            capture_output=True, text=True)

    def test_hooks_never_delete_user_rooms_or_groups(self):
        # Regression: clean-examples hat bei jedem Update Gruppen wie
        # AlleOben (Raum7-Raum12) geloescht, obwohl der "als Gruppe
        # uebernehmen"-Button genau solche Gruppen anlegt.
        for hook in ("postinstall.sh", "postupgrade.sh", "preupgrade.sh"):
            text = (ROOT / "loxberry" / hook).read_text(encoding="utf-8")
            self.assertNotIn("clean-examples", text, f"{hook} darf keine Konfiguration bereinigen")

    def test_upgrade_keeps_groups_matching_generated_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            lbhome = pathlib.Path(tmp) / "lbhome"
            folder = "caldav_extended_service"
            cfgdir = lbhome / "config" / "plugins" / folder
            bindir = lbhome / "bin" / "plugins" / folder
            cfgdir.mkdir(parents=True)
            bindir.mkdir(parents=True)
            for name in ("config.default.yaml", "restart.sh", "config_tool.py"):
                shutil.copy2(ROOT / "loxberry" / "bin" / name, bindir / name)

            rooms = "\n".join(
                f'  Raum{i}:\n    name: "Raum {i}"\n    aliases: []' for i in range(1, 13))
            user_config = (
                "service:\n  port: 5000\n"
                "rooms:\n" + rooms + "\n"
                "groups:\n"
                "  Alle:\n" + "".join(f"    - Raum{i}\n" for i in range(1, 13)) +
                "  AlleOben:\n" + "".join(f"    - Raum{i}\n" for i in range(7, 13)) +
                "  AlleUnten:\n" + "".join(f"    - Raum{i}\n" for i in range(1, 7)))
            (cfgdir / "config.yaml").write_text(user_config, encoding="utf-8")

            temp_path = pathlib.Path(tmp) / "upgrade-temp"
            self._run_hook("preupgrade.sh", lbhome, temp_path, folder)
            self._run_hook("postinstall.sh", lbhome, temp_path, folder)
            self._run_hook("postupgrade.sh", lbhome, temp_path, folder)

            cleaned = load_config(cfgdir / "config.yaml")
            self.assertEqual(
                {"Alle", "AlleOben", "AlleUnten"}, set(cleaned["groups"].keys()))
            self.assertEqual([f"Raum{i}" for i in range(7, 13)],
                             cleaned["groups"]["AlleOben"])
            self.assertEqual({f"Raum{i}" for i in range(1, 13)},
                             set(cleaned["rooms"].keys()))

    def test_upgrade_hooks_restore_existing_config_after_update_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            lbhome = pathlib.Path(tmp) / "lbhome"
            folder = "caldav_extended_service_abc"
            cfgdir = lbhome / "config" / "plugins" / folder
            bindir = lbhome / "bin" / "plugins" / folder
            cfgdir.mkdir(parents=True)
            bindir.mkdir(parents=True)
            shutil.copy2(ROOT / "loxberry" / "bin" / "config.default.yaml",
                         bindir / "config.default.yaml")
            shutil.copy2(ROOT / "loxberry" / "bin" / "restart.sh",
                         bindir / "restart.sh")
            shutil.copy2(ROOT / "loxberry" / "bin" / "config_tool.py",
                         bindir / "config_tool.py")

            custom_config = (
                'service:\n'
                '  host: "0.0.0.0"\n'
                '  port: 5055\n'
                '  cache_ttl_seconds: 123\n'
                '  timezone: "Europe/Berlin"\n'
                'calendar:\n'
                '  ics_url: "https://example.invalid/private.ics"\n'
                '  username: "user"\n'
                '  password: "secret"\n'
                'rooms:\n'
                '  Raum1: "Werkstatt"\n'
                'groups:\n'
                '  Alle:\n'
                '    - Raum1\n'
                'parsing:\n'
                '  use_prefixes: true\n')
            (cfgdir / "config.yaml").write_text(custom_config, encoding="utf-8")
            (cfgdir / "local-note.txt").write_text("keep me", encoding="utf-8")

            temp_path = pathlib.Path(tmp) / "upgrade-temp"
            self._run_hook("preupgrade.sh", lbhome, temp_path, folder)

            shutil.rmtree(cfgdir)
            cfgdir.mkdir(parents=True)
            self._run_hook("postinstall.sh", lbhome, temp_path, folder)
            self.assertNotEqual(
                custom_config,
                (cfgdir / "config.yaml").read_text(encoding="utf-8"))

            self._run_hook("postupgrade.sh", lbhome, temp_path, folder)

            self.assertEqual(
                custom_config,
                (cfgdir / "config.yaml").read_text(encoding="utf-8"))
            self.assertEqual(
                "keep me",
                (cfgdir / "local-note.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
