import base64
import pathlib
import sys
import unittest
from datetime import date, timedelta
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app  # noqa: E402


SIMPLE_ICS = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:test@example
DTSTART:20260101T080000Z
DTEND:20260101T090000Z
RRULE:FREQ=DAILY;COUNT=3
SUMMARY:Raum1
END:VEVENT
END:VCALENDAR
"""


class RuntimeSecurityTests(unittest.TestCase):
    def setUp(self):
        app._parsed_cache["data"].clear()

    def test_fwdays_is_clamped(self):
        self.assertEqual(0, app.parse_fwdays_value(-100, 30))
        self.assertEqual(app.MAX_FWDAYS, app.parse_fwdays_value(10**9, 30))
        self.assertEqual(30, app.parse_fwdays_value("invalid", 30))

    def test_requested_rooms_are_deduplicated_and_limited(self):
        requested = app.normalize_requested_rooms(
            "|".join(["Raum1", "Raum1"] + [f"Unknown{i}" for i in range(200)]))
        self.assertEqual(len(requested), app.MAX_REQUESTED_ROOMS)
        self.assertEqual(requested.count("Raum1"), 1)

    def test_api_error_never_returns_exception_details(self):
        client = app.app.test_client()
        with mock.patch.object(
                app, "build_loxone_payload",
                side_effect=RuntimeError("https://example.invalid/a.ics?token=TOPSECRET")):
            response = client.get("/caldav4lox_clone?fwdays=30")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("TOPSECRET", response.get_data(as_text=True))
        self.assertEqual(response.get_json(), {"error": "calendar processing failed"})

    def test_log_url_removes_tokens_and_embedded_credentials(self):
        safe = app.safe_url_for_log(
            "https://user:secret@calendar.example/private.ics?token=TOPSECRET")
        self.assertEqual(safe, "https://calendar.example/private.ics")

    def test_basic_auth_is_enforced_with_constant_time_comparison(self):
        client = app.app.test_client()
        with mock.patch.multiple(
                app, AUTH_REQUIRED=True, AUTH_CONFIGURED=True,
                ALLOW_UNAUTHENTICATED=False,
                API_USER="loxone", API_PASS="secret"):
            self.assertEqual(client.get("/").status_code, 401)
            token = base64.b64encode(b"loxone:secret").decode("ascii")
            with mock.patch.object(app, "parse_events_for_range", return_value=[]):
                response = client.get("/", headers={"Authorization": f"Basic {token}"})
            self.assertEqual(response.status_code, 200)

    def test_zero_refresh_disables_reload_timer(self):
        client = app.app.test_client()
        with mock.patch.multiple(
                app, DASHBOARD_REFRESH_SECONDS=0, ROOMS={}), \
                mock.patch.object(app, "parse_events_for_range", return_value=[]):
            response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("setTimeout(() => location.reload()", response.get_data(as_text=True))


class RuntimeResourceTests(unittest.TestCase):
    def setUp(self):
        app._parsed_cache["data"].clear()
        app._ics_cache["generation"] += 1

    def test_expanded_events_are_cached_by_date_range(self):
        start = date(2026, 1, 1)
        end = start + timedelta(days=30)
        original = app.Calendar.from_ical
        with mock.patch.object(app, "fetch_ics_sources", return_value=[("Test", SIMPLE_ICS)]), \
                mock.patch.object(app.Calendar, "from_ical", wraps=original) as parser:
            first = app.parse_events_for_range(start, end)
            second = app.parse_events_for_range(start, end)
        self.assertEqual(len(first), 3)
        self.assertIs(first, second)
        self.assertEqual(parser.call_count, 1)

    def test_multiple_groups_in_one_event_are_combined(self):
        with mock.patch.multiple(
                app,
                ROOMS={"Raum1": "Raum 1", "Raum2": "Raum 2"},
                ROOM_ALIASES={"Raum1": [], "Raum2": []},
                GROUPS={"Oben": ["Raum1"], "Unten": ["Raum2"]},
                USE_PREFIXES=False):
            self.assertEqual(
                set(app.match_text_to_targets("Oben Unten")),
                {"Raum1", "Raum2"},
            )


if __name__ == "__main__":
    unittest.main()
