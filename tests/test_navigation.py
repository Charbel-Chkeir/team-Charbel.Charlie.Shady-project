"""
Navigation and search improvements:
  - trip tabs / breadcrumb, clear buttons
  - "Add to my plan": day must be in the trip AND in that city's days,
    error shown inside the form, success goes back to the trip page
  - city suggestions while typing (/api/cities)
  - "Find a place in <city>": search INSIDE the city, never another city
  - date picker files (flatpickr) self-hosted and unchanged

Run from the project root:   python3 -m unittest -v
"""
import base64
import hashlib
import logging
import os
import re
import unittest
from pathlib import Path
from unittest import mock

import requests

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["OPENTRIPMAP_API_KEY"] = "test-key"

import api_client                                   # noqa: E402
from app import app, limiter                        # noqa: E402
from models import db, Trip                         # noqa: E402
from tests.test_api_client import DETAIL, FORECAST, PLACES, fake_response   # noqa: E402
from tests.test_multi_destination import CITIES, day                    # noqa: E402
from tests.test_trips import Browser                                     # noqa: E402

logging.disable(logging.CRITICAL)
limiter.enabled = False

ROOT = Path(__file__).resolve().parent.parent

# Shape of Open-Meteo's geocoding answer (only the fields we read)
GEOCODING = {"results": [
    {"name": "Florence", "latitude": 34.80, "longitude": -87.68, "feature_code": "PPLA2",
     "country_code": "US", "country": "United States", "admin1": "Alabama", "population": 40000},
    {"name": "Florence", "latitude": 43.77, "longitude": 11.25, "feature_code": "PPLA",
     "country_code": "IT", "country": "Italy", "admin1": "Tuscany", "population": 380000},
    {"name": "Florence River", "latitude": 1.0, "longitude": 1.0, "feature_code": "STM",
     "country_code": "XX", "country": "Nowhere"},                      # a river: skipped
    {"name": "Florence", "latitude": 43.77, "longitude": 11.25, "feature_code": "PPL",
     "country_code": "IT", "country": "Italy", "admin1": "Tuscany"},  # same town twice
]}


def fake_api(url, params=None, timeout=None):
    if "geocoding-api.open-meteo.com" in url:
        return fake_response(json_data=GEOCODING)
    if url.endswith("/geoname"):
        found = CITIES.get(params["name"].lower())
        if not found:
            return fake_response(json_data={"status": "NOT_FOUND"})
        name, country, lat, lon = found
        if params.get("country") and params["country"] != country:
            return fake_response(json_data={"status": "NOT_FOUND"})
        return fake_response(json_data={"name": name, "country": country, "lat": lat,
                                        "lon": lon, "status": "OK"})
    if url.endswith("/radius"):
        return fake_response(json_data=PLACES)   # Small statue (N1), National Museum (W2)
    if url.endswith("/xid/W2"):
        return fake_response(json_data=DETAIL)   # National Museum, in Beirut
    if "open-meteo" in url:
        return fake_response(json_data=FORECAST)
    return fake_response(status=404, json_data={})


class NavigationTests(unittest.TestCase):

    def setUp(self):
        api_client.clear_cache()
        patcher = mock.patch("api_client.requests.get", side_effect=fake_api)
        self.get_mock = patcher.start()
        self.addCleanup(patcher.stop)
        self.user = Browser()
        # A = Beirut (days 10-11), B = Byblos (days 11-13)
        self.user.new_trip(title="Lebanon tour",
                           stops=[("Beirut", day(10), day(11)), ("Byblos", day(11), day(13))])
        self.trip_id = self.user.last_trip()

    def page(self, url, who=None):
        r = (who or self.user).get(url)
        return r.status_code, r.get_data(as_text=True)

    def calls(self, ending):
        return [c for c in self.get_mock.call_args_list if c.args[0].endswith(ending)]

    # ---------- 1-2. navigation and buttons ----------
    def test_trip_page_tabs_and_buttons(self):
        code, html = self.page(f"/trips/{self.trip_id}")
        self.assertEqual(code, 200)
        nav = html[html.index('class="trip-nav"'):html.index("</nav>", html.index('class="trip-nav"'))]
        self.assertIn("All my trips", nav)
        self.assertIn('aria-current="page">🗺️ Overview', nav)
        for pos, city in [(0, "Beirut"), (1, "Byblos")]:
            self.assertIn(f"/trips/{self.trip_id}/stops/{pos}/ideas", nav)
            self.assertIn(city, nav)
        self.assertNotIn("💡 Suggested activities", html)        # removed: the tabs lead there
        self.assertRegex(html, r'class="route-city"><span class="num stop-letter"[^>]*>A</span>\s*Beirut')
        self.assertIn(f'/trips/{self.trip_id}/stops/1/ideas#find">🔎 Find a place in Byblos', html)

    def test_switch_trip_lists_only_my_other_trips(self):
        self.user.new_trip(title="Second trip")
        other = Browser()
        other.new_trip(title="Not mine")
        code, html = self.page(f"/trips/{self.trip_id}")
        self.assertIn("Switch trip", html)
        self.assertIn("Second trip", html)
        self.assertNotIn("Not mine", html)

    def test_destination_tab_is_current_on_its_page(self):
        code, html = self.page(f"/trips/{self.trip_id}/stops/1/ideas")
        self.assertEqual(code, 200)
        self.assertRegex(html, r'aria-current="page">\s*<span class="num stop-letter"[^>]*>B</span>\s*Byblos')

    def test_place_breadcrumb_only_for_my_trip(self):
        code, html = self.page(f"/place/W2?trip={self.trip_id}")
        self.assertIn('class="breadcrumb"', html)
        self.assertIn("Lebanon tour", html)
        self.assertRegex(html, r'<option value="%d" selected>Lebanon tour' % self.trip_id)
        stranger = Browser()
        code, html = self.page(f"/place/W2?trip={self.trip_id}", who=stranger)
        self.assertEqual(code, 200)
        self.assertNotIn('class="breadcrumb"', html)       # not their trip: nothing shown
        self.assertNotIn("Lebanon tour", html)

    # ---------- 3. adding a place: right day, clear error, back to the trip ----------
    def test_day_outside_the_city_is_refused_inside_the_form(self):
        # National Museum is in Beirut (2 km); Beirut = days 10-11 only
        r = self.user.add_place(self.trip_id, visit_date=day(13), next="/place/W2")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.location.endswith("/place/W2#add-W2"))      # back to THAT form
        html = self.user.get(r.location).get_data(as_text=True)
        self.assertRegex(html, r'class="form-error" role="alert">Not added\. “National Museum” is in Beirut')
        self.assertIn('data-day-select autofocus aria-invalid="true"', html)   # the day box is marked
        self.assertRegex(html, r'<option value="%d" selected>Lebanon tour' % self.trip_id)  # trip kept
        with app.app_context():
            self.assertEqual(db.session.get(Trip, self.trip_id).items, [])
        # The message is shown once, not again on the next page
        self.assertNotIn("form-error", self.user.get("/place/W2").get_data(as_text=True))

    def test_day_outside_the_trip_is_refused(self):
        r = self.user.add_place(self.trip_id, visit_date=day(30), next="/place/W2")
        html = self.user.get(r.location).get_data(as_text=True)
        self.assertIn("Not added.", html)
        with app.app_context():
            self.assertEqual(db.session.get(Trip, self.trip_id).items, [])

    def test_success_goes_to_the_trip_page(self):
        r = self.user.add_place(self.trip_id, visit_date=day(10), visit_time="09:30", next="/place/W2")
        with app.app_context():
            item = db.session.get(Trip, self.trip_id).items[0]
        self.assertTrue(r.location.endswith(f"/trips/{self.trip_id}#item-{item.id}"))
        html = self.user.get(r.location).get_data(as_text=True)
        self.assertIn("Added “National Museum”: Day 1", html)
        self.assertIn("at 09:30.", html)
        # Adding it again: no duplicate, shown where it already is
        r = self.user.add_place(self.trip_id, visit_date=day(11))
        self.assertTrue(r.location.endswith(f"#item-{item.id}"))
        with app.app_context():
            self.assertEqual(len(db.session.get(Trip, self.trip_id).items), 1)

    def test_place_page_offers_only_that_citys_days(self):
        code, html = self.page(f"/place/W2?trip={self.trip_id}")
        group = re.search(r'<optgroup label="Lebanon tour · your days in Beirut".*?</optgroup>', html, re.S).group(0)
        self.assertIn(day(10), group)
        self.assertIn(day(11), group)
        self.assertNotIn(day(12), group)                    # a Byblos-only day

    def test_edit_day_is_a_list_of_the_citys_days(self):
        self.user.add_place(self.trip_id, visit_date=day(10))
        code, html = self.page(f"/trips/{self.trip_id}")
        box = html[html.index('class="stop-edit"'):]
        self.assertRegex(box, r'<select id="item-day-\d+" name="visit_date"')
        self.assertNotIn('type="date" name="visit_date"', box)
        with app.app_context():
            item_id = db.session.get(Trip, self.trip_id).items[0].id
        r = self.user.post(f"/trips/{self.trip_id}/items/{item_id}/update",
                           {"visit_date": day(12), "notes": "x"})
        html = self.user.get(r.location).get_data(as_text=True)
        self.assertIn("Not saved.", html)
        self.assertIn("is in Beirut", html)

    # ---------- no two places at the same time ----------
    def item_ids(self):
        with app.app_context():
            return [i.id for i in db.session.get(Trip, self.trip_id).items]

    def test_same_time_same_day_is_refused(self):
        self.user.add_place(self.trip_id, xid="N5", name="Pigeon Rocks", visit_date=day(10), visit_time="12:30")
        r = self.user.add_place(self.trip_id, visit_date=day(10), visit_time="12:30", next="/place/W2")
        self.assertTrue(r.location.endswith("/place/W2#add-W2"))
        html = self.user.get(r.location).get_data(as_text=True)
        self.assertIn("you already have “Pigeon Rocks”. Choose another time.", html)
        self.assertRegex(html, r'name="visit_time" data-time-select[^>]*aria-invalid="true"')   # the TIME box is marked
        self.assertNotRegex(html, r'name="visit_date" data-day-select[^>]*aria-invalid')
        self.assertEqual(len(self.item_ids()), 1)
        # another time, or the same time on another day: fine
        self.user.add_place(self.trip_id, visit_date=day(10), visit_time="12:45")
        self.user.add_place(self.trip_id, xid="N6", name="Corniche", visit_date=day(11), visit_time="12:30")
        self.assertEqual(len(self.item_ids()), 3)

    def test_moving_to_a_taken_time_is_refused_but_old_clash_can_be_saved(self):
        self.user.add_place(self.trip_id, visit_date=day(10), visit_time="12:30")
        self.user.add_place(self.trip_id, xid="N5", name="Pigeon Rocks", visit_date=day(10), visit_time="15:00")
        museum, rocks = self.item_ids()
        r = self.user.post(f"/trips/{self.trip_id}/items/{rocks}/update",
                           {"visit_date": day(10), "visit_time": "12:30"})
        self.assertIn("Choose another time.", self.user.get(r.location).get_data(as_text=True))
        # an old clash (made before this rule) does not block changing the notes
        with app.app_context():
            from models import TripItem
            from datetime import time
            db.session.get(TripItem, rocks).visit_time = time(12, 30)
            db.session.commit()
        r = self.user.post(f"/trips/{self.trip_id}/items/{rocks}/update",
                           {"visit_date": day(10), "visit_time": "12:30", "notes": "sunset"})
        self.assertIn("Updated", self.user.get(r.location).get_data(as_text=True))

    def test_time_is_a_menu_with_the_used_times(self):
        self.user.add_place(self.trip_id, visit_date=day(10), visit_time="12:30")
        html = self.page(f"/trips/{self.trip_id}")[1]
        self.assertNotIn('type="time"', html)
        self.assertIn('<optgroup label="Afternoon">', html)
        self.assertIn('<option value="12:30" selected>12:30</option>', html)
        self.assertIn('"12:30": {"id": ', html.replace("&#34;", '"'))      # data-taken for app.js
        html = self.page(f"/place/W2?trip={self.trip_id}")[1]
        self.assertIn("data-taken=", html)
        self.assertIn("National Museum", html)

    def test_messages_hide_by_themselves(self):
        r = self.user.add_place(self.trip_id, visit_date=day(10))
        html = self.user.get(r.location).get_data(as_text=True)
        self.assertIn('class="flash" data-autohide', html)
        self.assertIn('<div role="alert">', html)        # screen readers announce it
        self.assertIn("data-flash-close", html)

    # ---------- 4. city suggestions ----------
    def test_city_suggestions(self):
        data = app.test_client().get("/api/cities?q=flor").get_json()
        self.assertEqual([(c["name"], c["country"]) for c in data["cities"]],
                         [("Florence", "IT"), ("Florence", "US")])          # biggest first, no river, no twin
        self.assertEqual(data["cities"][0]["label"], "Florence, Tuscany, Italy")
        params = self.calls("/v1/search")[0].kwargs["params"]
        self.assertEqual(params["name"], "flor")

    def test_city_suggestions_need_3_valid_letters(self):
        self.get_mock.reset_mock()
        for q in ["", "fl", "<script>", "rom<e", "x" * 79 + "<"]:
            r = app.test_client().get("/api/cities", query_string={"q": q})
            self.assertEqual((r.status_code, r.get_json()), (200, {"cities": []}), q)
        self.assertEqual(self.calls("/v1/search"), [])           # the API is never called

    def test_city_suggestions_when_the_service_is_down(self):
        self.get_mock.side_effect = requests.ConnectionError("down")
        r = app.test_client().get("/api/cities?q=rome")
        # 503 = the suggestion service is down; still an empty list, so the
        # user can keep typing and search by name
        self.assertEqual((r.status_code, r.get_json()), (503, {"cities": []}))

    def test_country_from_a_suggestion_is_used(self):
        code, html = self.page("/search?city=Byblos&country=LB")
        self.assertEqual(code, 200)
        self.assertEqual(self.calls("/geoname")[-1].kwargs["params"]["country"], "LB")
        code, html = self.page("/search?city=Byblos&country=FR")      # Byblos is not in France
        self.assertEqual(code, 404)
        api_client.clear_cache()
        code, html = self.page("/search?city=Byblos&country=<b>")      # bad code: ignored
        self.assertEqual(code, 200)
        self.assertNotIn("country", self.calls("/geoname")[-1].kwargs["params"])

    def test_trip_form_uses_the_country_of_the_suggestion(self):
        self.get_mock.reset_mock()
        self.user.post("/trips/new", {"title": "T", "stop_city": "Tyre", "stop_country": "LB",
                                      "stop_start": day(20), "stop_end": day(21)})
        self.assertEqual(self.calls("/geoname")[-1].kwargs["params"]["country"], "LB")
        html = self.page("/trips/new")[1]
        self.assertIn('name="stop_country"', html)
        self.assertIn("data-city-suggest", html)

    # ---------- 5. find a place INSIDE the city ----------
    def test_find_a_place_inside_the_city(self):
        api_client.clear_cache()
        self.get_mock.reset_mock()
        code, html = self.page("/search?city=Beirut&country=LB&q=museum")
        self.assertEqual(code, 200)
        self.assertIn("1 place in Beirut match “museum”", html)
        self.assertIn("National Museum", html)
        self.assertNotIn("Small statue", html)
        self.assertEqual(len(self.calls("/geoname")), 1)       # "museum" is NOT looked up as a city
        self.assertIn('name="city" value="Beirut"', html)       # the city travels with the search
        self.assertIn("Change city", html)

    def test_find_ignores_accents_and_case(self):
        code, html = self.page("/search?city=Beirut&q=NATIONAL%20mus%C3%A9um")
        self.assertIn("National Museum", html)

    def test_find_with_no_match_or_bad_text(self):
        code, html = self.page("/search?city=Beirut&q=zzzz")
        self.assertEqual(code, 200)
        self.assertIn("No place in Beirut matches “zzzz”", html)
        code, html = self.page("/search?city=Beirut&q=%3Cscript%3E")
        self.assertEqual(code, 200)                              # the city is still shown
        self.assertIn("Use letters, numbers", html)
        self.assertNotIn("<script>", html)

    def test_find_on_the_destination_page_uses_its_coordinates(self):
        code, html = self.page(f"/trips/{self.trip_id}/stops/1/ideas?q=statue")
        self.assertEqual(code, 200)
        self.assertIn("Find a place in Byblos", html)
        self.assertIn("Small statue", html)
        self.assertNotIn("National Museum</a>", html)
        radius = self.calls("/radius")[-1].kwargs["params"]
        self.assertEqual((radius["lat"], radius["lon"]), (34.12, 35.65))   # Byblos, saved with the trip
        self.assertIn("q=statue", html)                                    # kept in the category links

    # ---------- 6. date picker ----------
    def test_date_picker_loaded_in_order_and_unchanged(self):
        html = app.test_client().get("/").get_data(as_text=True)
        order = [html.index(name) for name in ("flatpickr.min.js", "js/dates.js", "js/app.js")]
        self.assertEqual(order, sorted(order))
        readme = (ROOT / "static/vendor/flatpickr/README.txt").read_text()
        for name in ("flatpickr.min.js", "flatpickr.min.css"):
            data = (ROOT / "static/vendor/flatpickr" / name).read_bytes()
            digest = base64.b64encode(hashlib.sha256(data).digest()).decode()
            self.assertIn(f"{name}  {digest}", readme)
            self.assertEqual(app.test_client().get(f"/static/vendor/flatpickr/{name}").status_code, 200)

    def test_visit_date_of_a_review_cannot_be_in_the_future(self):
        html = self.page("/place/W2")[1]
        self.assertRegex(html, r'name="visited_on" max="\d{4}-\d\d-\d\d"')


if __name__ == "__main__":
    unittest.main()
