"""
Suggested activities ("Ideas") for one destination of a trip.

Run from the project root:   python3 -m unittest -v
"""
import logging
import os
import unittest
from unittest import mock

import requests

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["OPENTRIPMAP_API_KEY"] = "test-key"

import api_client                                   # noqa: E402
from app import app, limiter                        # noqa: E402
from tests.test_multi_destination import fake_api as geo_api, day       # noqa: E402
from tests.test_api_client import PLACES, fake_response                 # noqa: E402
from tests.test_trips import Browser                                     # noqa: E402

logging.disable(logging.CRITICAL)
limiter.enabled = False


def fake_api(url, params=None, timeout=None):
    if url.endswith("/radius"):
        return fake_response(json_data=PLACES)       # National Museum (W2), Small statue (N1)
    return geo_api(url, params, timeout)


class IdeasTests(unittest.TestCase):

    def setUp(self):
        api_client.clear_cache()
        patcher = mock.patch("api_client.requests.get", side_effect=fake_api)
        self.get_mock = patcher.start()
        self.addCleanup(patcher.stop)
        self.user = Browser()
        self.user.new_trip(stops=[("Beirut", day(10), day(11)), ("Byblos", day(11), day(13))])
        self.trip_id = self.user.last_trip()
        self.url = f"/trips/{self.trip_id}/stops/1/ideas"            # B = Byblos

    def test_ideas_for_one_destination(self):
        page = self.user.get(self.url).get_data(as_text=True)
        self.assertIn("Suggested activities in Byblos", page)
        self.assertIn("National Museum", page)
        self.assertEqual(page.count('name="visit_date"'), 2)          # one add form per idea
        self.assertIn(f'value="{day(11)}"', page)                     # Byblos days only ...
        self.assertIn(f'value="{day(13)}"', page)
        self.assertNotIn(f'value="{day(10)}"', page)                  # ... not Beirut's
        radius = [c for c in self.get_mock.call_args_list if c.args[0].endswith("/radius")][0]
        self.assertEqual((radius.kwargs["params"]["lat"], radius.kwargs["params"]["lon"]), (34.12, 35.65))

    def test_add_from_ideas_goes_to_the_trip_page(self):
        r = self.user.add_place(self.trip_id, xid="W2", name="National Museum", stop="1",
                                visit_date=day(12), visit_time="10:00", next=self.url + "?kind=all")
        with app.app_context():
            from models import db, Trip
            item_id = db.session.get(Trip, self.trip_id).items[0].id
        self.assertTrue(r.location.endswith(f"/trips/{self.trip_id}#item-{item_id}"))
        page = self.user.client.get(r.location).get_data(as_text=True)
        self.assertIn("Added “National Museum”: Day 3", page)
        self.assertIn("Byblos at 10:00.", page)
        with app.app_context():
            from models import db, Trip
            item = db.session.get(Trip, self.trip_id).items[0]
            self.assertEqual((item.place_name, item.visit_date.isoformat(), item.visit_time.strftime("%H:%M")),
                             ("National Museum", day(12), "10:00"))
        page = self.user.get(self.url).get_data(as_text=True)
        self.assertIn("✓ In your plan", page)
        self.assertEqual(page.count('name="visit_date"'), 1)          # only the other idea left

    def test_unknown_destination_and_other_user(self):
        self.assertEqual(self.user.get(f"/trips/{self.trip_id}/stops/9/ideas").status_code, 404)
        self.assertEqual(Browser().get(self.url).status_code, 403)

    def test_bad_filters_fall_back(self):
        self.assertEqual(self.user.get(self.url + "?kind=weapons&page=abc").status_code, 200)

    def test_api_down_shows_message(self):
        self.get_mock.side_effect = requests.Timeout
        page = self.user.get(self.url).get_data(as_text=True)
        self.assertIn("taking too long", page)

    def test_trip_page_links_to_ideas(self):
        page = self.user.get(f"/trips/{self.trip_id}").get_data(as_text=True)
        self.assertIn(f"/trips/{self.trip_id}/stops/0/ideas", page)
        self.assertIn(f"/trips/{self.trip_id}/stops/1/ideas", page)


if __name__ == "__main__":
    unittest.main()
