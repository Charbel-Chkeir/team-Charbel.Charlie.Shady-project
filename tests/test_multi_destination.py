"""
Multi-destination trips: several cities per trip, each with its own dates.
Also the one-time migration of old single-destination trips.

Real app + in-memory database + fake API answers. Run:  python3 -m unittest -v
"""
import logging
import os
import re
import unittest
from datetime import date, timedelta
from unittest import mock

import requests
from werkzeug.datastructures import MultiDict

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["OPENTRIPMAP_API_KEY"] = "test-key"

import api_client                                   # noqa: E402
from app import app, limiter                        # noqa: E402
from migrations import add_stops_to_old_trips       # noqa: E402
from models import db, Trip, TripStop               # noqa: E402
import validators as v                              # noqa: E402
from tests.test_api_client import FORECAST, fake_response     # noqa: E402
from tests.test_trips import Browser, trip_form, items_of     # noqa: E402

logging.disable(logging.CRITICAL)
limiter.enabled = False

CITIES = {"beirut": ("Beirut", "LB", 33.89, 35.50),
          "byblos": ("Byblos", "LB", 34.12, 35.65),
          "tyre": ("Tyre", "LB", 33.27, 35.20)}


def fake_api(url, params=None, timeout=None):
    if url.endswith("/geoname"):
        found = CITIES.get(params["name"].lower())
        if not found:
            return fake_response(json_data={"status": "NOT_FOUND"})
        name, country, lat, lon = found
        return fake_response(json_data={"name": name, "country": country, "lat": lat,
                                        "lon": lon, "status": "OK"})
    if "open-meteo" in url:
        return fake_response(json_data=FORECAST)
    return fake_response(status=404, json_data={})


def day(n):
    """A date n days from today, as the form sends it."""
    return (date.today() + timedelta(days=n)).isoformat()


def geoname_calls(get_mock):
    return sum(1 for c in get_mock.call_args_list if c.args[0].endswith("/geoname"))


class MultiDestinationTests(unittest.TestCase):

    def setUp(self):
        api_client.clear_cache()
        patcher = mock.patch("api_client.requests.get", side_effect=fake_api)
        self.get_mock = patcher.start()
        self.addCleanup(patcher.stop)
        self.user = Browser()

    def stops_of(self, trip_id):
        with app.app_context():
            return [(s.position, s.city, s.country, s.lat, str(s.start_date), str(s.end_date))
                    for s in db.session.get(Trip, trip_id).stops]

    def create(self, stops, title="Lebanon tour"):
        r = self.user.new_trip(stops=stops, title=title)
        return r, (self.user.last_trip() if r.status_code == 302 else None)

    # ---------- create ----------
    def test_three_destinations(self):
        r, trip_id = self.create([("Beirut", day(10), day(12)), ("Byblos", day(12), day(14)),
                                  ("", "", ""),                       # empty row: ignored
                                  ("Tyre", day(15), day(16))])
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.stops_of(trip_id), [
            (0, "Beirut", "LB", 33.89, day(10), day(12)),
            (1, "Byblos", "LB", 34.12, day(12), day(14)),
            (2, "Tyre", "LB", 33.27, day(15), day(16))])
        with app.app_context():
            trip = db.session.get(Trip, trip_id)
            self.assertEqual(trip.destination, "Beirut → Byblos → Tyre")     # summary label
            self.assertEqual((str(trip.start_date), str(trip.end_date)), (day(10), day(16)))
            self.assertEqual(trip.days, 7)
            self.assertEqual([s.city for s in trip.stops_on(date.today() + timedelta(days=12))],
                             ["Beirut", "Byblos"])                          # travel day

    def test_order_and_rules(self):
        cases = [
            ([("Beirut", day(10), day(13)), ("Byblos", day(12), day(14))], "Arrive on or after"),
            ([("Beirut", day(10), day(9))], "Departure cannot be before arrival"),
            ([("", "", "")], "Add at least one destination"),
            ([("Beirut", day(1), day(40)), ("Byblos", day(41), day(70))], "at most 60 days in total"),
            ([("Beirut", day(i), day(i)) for i in range(1, 12)], "at most 10 destinations"),
            ([("Beirut", day(10), day(11)), ("Nowhereville", day(11), day(12))], "could not find a city"),
        ]
        for stops, message in cases:
            r, trip_id = self.create(stops)
            self.assertEqual(r.status_code, 400, message)
            self.assertIn(message, r.get_data(as_text=True))

    def test_error_keeps_what_was_typed(self):
        r, _ = self.create([("Beirut", day(10), day(13)), ("Byblos", day(12), day(14))])
        page = r.get_data(as_text=True)
        self.assertIn('value="Byblos"', page)                  # the rows come back filled in
        self.assertIn("has-error", page)                       # the wrong row is marked

    def test_api_down_still_saves_the_trip(self):
        self.get_mock.side_effect = requests.Timeout
        r, trip_id = self.create([("Beirut", day(10), day(11)), ("Byblos", day(11), day(12))])
        self.assertEqual(r.status_code, 302)
        self.assertEqual([s[3] for s in self.stops_of(trip_id)], [None, None])   # no coordinates

    # ---------- trip page ----------
    def test_trip_page_route_days_and_map(self):
        _, trip_id = self.create([("Beirut", day(10), day(11)), ("Byblos", day(11), day(12))])
        self.user.add_place(trip_id, visit_date=day(11))
        page = self.user.get(f"/trips/{trip_id}").get_data(as_text=True)
        self.assertIn("Beirut → Byblos", page)                 # day heading on the travel day
        data = json_map(page)
        stops = [m for m in data["markers"] if m["kind"] == "stop"]
        self.assertEqual([m["label"] for m in stops], ["A", "B"])
        self.assertEqual(data["route"], [[33.89, 35.5], [34.12, 35.65]])
        self.assertEqual([m["label"] for m in data["markers"] if m["kind"] == "place"], ["1"])

    def test_weather_only_for_destinations_in_the_next_7_days(self):
        _, trip_id = self.create([("Beirut", day(0), day(2)), ("Byblos", day(20), day(22))])
        self.get_mock.reset_mock()
        page = self.user.get(f"/trips/{trip_id}").get_data(as_text=True)
        self.assertIn("Weather forecast for Beirut", page)
        self.assertNotIn("Weather forecast for Byblos", page)
        meteo = [c for c in self.get_mock.call_args_list if "open-meteo" in c.args[0]]
        self.assertEqual(len(meteo), 1)

    # ---------- edit ----------
    def test_edit_reuses_known_cities_and_unschedules(self):
        _, trip_id = self.create([("Beirut", day(10), day(11)), ("Byblos", day(11), day(14))])
        self.user.add_place(trip_id, visit_date=day(14),            # on the last day,
                            place_lat="34.12", place_lon="35.65")   # a place in Byblos
        self.get_mock.reset_mock()
        r = self.user.post(f"/trips/{trip_id}/edit", trip_form("Shorter", [
            ("Beirut", day(10), day(11)), ("Tyre", day(11), day(12))]))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(geoname_calls(self.get_mock), 1)           # only Tyre was looked up
        self.assertEqual([s[1] for s in self.stops_of(trip_id)], ["Beirut", "Tyre"])
        self.assertIsNone(items_of(trip_id)[0][1])                  # day 14 left the trip

    def test_edit_form_shows_the_stops(self):
        _, trip_id = self.create([("Beirut", day(10), day(11)), ("Byblos", day(11), day(14))])
        page = self.user.get(f"/trips/{trip_id}/edit").get_data(as_text=True)
        self.assertEqual(page.count('name="stop_city"'), 2 + 2)     # 2 rows + template + noscript
        self.assertIn('value="Byblos"', page)

    def test_other_user_gets_403_on_edit(self):
        _, trip_id = self.create([("Beirut", day(10), day(11))])
        intruder = Browser()
        r = intruder.post(f"/trips/{trip_id}/edit", trip_form("x", [("Tyre", day(1), day(2))]))
        self.assertEqual(r.status_code, 403)
        self.assertEqual([s[1] for s in self.stops_of(trip_id)], ["Beirut"])


class MigrationTests(unittest.TestCase):

    def test_old_trip_gets_one_stop_once(self):
        with app.app_context():
            from models import User
            user = User(email="old@test.com", password_hash="x")
            db.session.add(user)
            db.session.commit()
            old = Trip(user_id=user.id, title="Old trip", destination="Rome", dest_lat=41.9,
                       dest_lon=12.5, start_date=date(2027, 5, 1), end_date=date(2027, 5, 4))
            db.session.add(old)
            db.session.commit()
            self.assertEqual(old.stops, [])                        # like a trip made before

            self.assertGreaterEqual(add_stops_to_old_trips(), 1)
            stops = TripStop.query.filter_by(trip_id=old.id).all()
            self.assertEqual([(s.position, s.city, s.lat, s.start_date, s.end_date) for s in stops],
                             [(0, "Rome", 41.9, date(2027, 5, 1), date(2027, 5, 4))])

            self.assertEqual(add_stops_to_old_trips(), 0)          # second run: nothing to do
            self.assertEqual(TripStop.query.filter_by(trip_id=old.id).count(), 1)


class StopValidatorTests(unittest.TestCase):

    def check(self, rows):
        form = MultiDict([("title", "T")] + [(k, x) for r in rows
                                             for k, x in zip(("stop_city", "stop_start", "stop_end"), r)])
        return v.validate_trip(form)

    def test_travel_day_allowed_overlap_refused(self):
        errors, data = self.check([("Rome", "2027-03-01", "2027-03-03"),
                                   ("Florence", "2027-03-03", "2027-03-05")])
        self.assertEqual(errors, {})
        self.assertEqual((str(data["start_date"]), str(data["end_date"])), ("2027-03-01", "2027-03-05"))
        errors, _ = self.check([("Rome", "2027-03-01", "2027-03-04"),
                                ("Florence", "2027-03-03", "2027-03-05")])
        self.assertIn("stop-1", errors)                            # the error is on row 2

    def test_errors_point_to_the_right_row(self):
        errors, _ = self.check([("Rome", "2027-03-01", "2027-03-02"), ("", "", ""),
                                ("R0me", "2027-03-03", "2027-03-04")])
        self.assertEqual(list(errors), ["stop-2"])                 # 3rd row as displayed


def json_map(page):
    import html
    import json
    return json.loads(html.unescape(re.search(r"data-map='([^']*)'", page).group(1)))


if __name__ == "__main__":
    unittest.main()
