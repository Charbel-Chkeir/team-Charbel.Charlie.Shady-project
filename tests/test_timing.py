"""
Timing: a planned place can have a time (09:30); each day is listed by time.
Also the migration that adds the new column to an EXISTING trip_item table.

Run from the project root:   python3 -m unittest -v
"""
import logging
import os
import unittest
from datetime import date, timedelta, time
from unittest import mock

from sqlalchemy import create_engine, inspect, text

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["OPENTRIPMAP_API_KEY"] = "test-key"

import api_client                                   # noqa: E402
from app import app, limiter                        # noqa: E402
from migrations import add_missing_columns          # noqa: E402
from models import db, Trip                         # noqa: E402
from tests.test_routes import fake_api              # noqa: E402
from tests.test_trips import Browser                # noqa: E402

logging.disable(logging.CRITICAL)
limiter.enabled = False

DAY = date.today() + timedelta(days=10)


class TimingTests(unittest.TestCase):

    def setUp(self):
        api_client.clear_cache()
        patcher = mock.patch("api_client.requests.get", side_effect=fake_api)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = Browser()
        self.user.new_trip(start_date=DAY.isoformat(), end_date=(DAY + timedelta(days=2)).isoformat())
        self.trip_id = self.user.last_trip()

    def plan(self, xid, name, when=None, **extra):
        return self.user.add_place(self.trip_id, xid=xid, name=name,
                                   visit_date=(when or DAY).isoformat(), **extra)

    def items(self):
        with app.app_context():
            trip = db.session.get(Trip, self.trip_id)
            return [(i.place_name, i.visit_time) for i in trip.items], trip.move_options(), \
                   {i.place_name: i.id for i in trip.items}

    def test_day_is_sorted_by_time_untimed_last(self):
        self.plan("N1", "Lunch spot", visit_time="13:00")
        self.plan("N2", "Free walk")                                   # no time
        self.plan("N3", "Museum", visit_time="09:30")
        order, moves, ids = self.items()
        self.assertEqual(order, [("Museum", time(9, 30)), ("Lunch spot", time(13, 0)), ("Free walk", None)])
        self.assertNotIn(ids["Museum"], moves)                         # timed: no arrows
        self.assertEqual(moves[ids["Free walk"]], (False, False))      # the only untimed one
        page = self.user.get(f"/trips/{self.trip_id}").get_data(as_text=True)
        self.assertLess(page.index("09:30"), page.index("13:00"))

    def test_time_needs_a_day_and_a_valid_value(self):
        self.user.add_place(self.trip_id, xid="N1", name="A", visit_time="10:00")      # no day
        self.plan("N2", "B", visit_time="25:99")
        order, _, _ = self.items()
        self.assertEqual(order, [])                                    # nothing saved

    def test_edit_time_and_arrows_only_move_untimed(self):
        self.plan("N1", "First")
        self.plan("N2", "Second")
        _, _, ids = self.items()
        self.user.post(f"/trips/{self.trip_id}/items/{ids['Second']}/update",
                       {"visit_date": DAY.isoformat(), "visit_time": "08:00", "notes": ""})
        order, moves, _ = self.items()
        self.assertEqual(order[0], ("Second", time(8, 0)))             # now first by time
        self.user.post(f"/trips/{self.trip_id}/items/{ids['Second']}/move", {"direction": "down"})
        order, _, _ = self.items()
        self.assertEqual([n for n, _ in order], ["Second", "First"])   # timed: move ignored


class AddColumnMigrationTests(unittest.TestCase):

    def test_adds_visit_time_to_an_old_table_once(self):
        engine = create_engine("sqlite://")
        with engine.begin() as connection:                 # trip_item as it was before
            connection.execute(text("CREATE TABLE trip_item (id INTEGER PRIMARY KEY, place_name VARCHAR(255))"))
            connection.execute(text("INSERT INTO trip_item (place_name) VALUES ('Colosseum')"))
        self.assertEqual(add_missing_columns(engine), ["trip_item.visit_time"])
        self.assertIn("visit_time", [c["name"] for c in inspect(engine).get_columns("trip_item")])
        with engine.connect() as connection:               # the old row is still there
            self.assertEqual(connection.execute(text("SELECT place_name FROM trip_item")).scalar(), "Colosseum")
        self.assertEqual(add_missing_columns(engine), [])  # second run: nothing to do
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
