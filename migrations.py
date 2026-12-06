"""
migrations.py -- one-time data migration for multi-destination trips.

Before this feature a trip had ONE destination, stored in the Trip row
(destination, dest_lat, dest_lon, start_date, end_date). Now destinations are
rows of the new TripStop table. This gives every old trip one stop made from
its old destination, so no saved trip is lost.

- Safe to run many times: only trips that have NO stop yet are changed.
- Runs automatically when the app starts (app.py), so Render migrates by
  itself on the next deploy. It can also be run by hand:
      python3 migrations.py                                     (local app.db)
      DATABASE_URL="<External Database URL>" python3 migrations.py   (Render)
- The new trip_stop table itself is created by db.create_all(): adding a NEW
  table needs no reset; only changing an EXISTING table would.
"""
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from models import db, Trip, TripStop


# Columns added to tables that ALREADY exist on Render. db.create_all() only
# creates missing tables, never missing columns, so they are added here.
# (table, column, SQL type) -- fixed values written here, never user input.
NEW_COLUMNS = [
    ("trip_item", "visit_time", "TIME"),
    ("user", "display_name", "VARCHAR(40)"),
]


def add_missing_columns(engine=None):
    """ALTER TABLE ... ADD COLUMN for each NEW_COLUMNS entry that is missing.
    Existing rows keep their data; the new column starts empty (NULL)."""
    engine = engine or db.engine
    added = []
    for table, column, sql_type in NEW_COLUMNS:
        inspector = inspect(engine)
        if table not in inspector.get_table_names():
            continue                    # brand-new database: create_all made it complete
        if column in [c["name"] for c in inspector.get_columns(table)]:
            continue                    # already there
        try:
            with engine.begin() as connection:
                # Names in double quotes: "user" is a reserved word in PostgreSQL
                connection.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {sql_type}'))
            added.append(f"{table}.{column}")
        except (OperationalError, ProgrammingError):
            pass                        # another Gunicorn worker added it a moment ago
    return added


def add_stops_to_old_trips():
    """Give each trip without stops one stop from its old destination.
    Returns how many trips were converted."""
    old_trips = Trip.query.filter(~Trip.stops.any()).all()
    for trip in old_trips:
        db.session.add(TripStop(trip_id=trip.id, position=0,
                                city=trip.destination[:80],
                                lat=trip.dest_lat, lon=trip.dest_lon,
                                start_date=trip.start_date, end_date=trip.end_date))
    try:
        db.session.commit()
    except IntegrityError:
        # Two Gunicorn workers starting together: the other one was faster.
        # UNIQUE (trip_id, position) stopped the duplicate; nothing to do.
        db.session.rollback()
        return 0
    return len(old_trips)


if __name__ == "__main__":
    from app import app            # importing app already runs the migration once
    with app.app_context():
        print("Columns added this time:", add_missing_columns() or "none (already up to date)")
        remaining = Trip.query.filter(~Trip.stops.any()).count()
        print(f"Trips still without a destination stop: {remaining}")
