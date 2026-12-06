"""Database models -- the ONLY data WanderWise stores.

Places, descriptions and weather come from the APIs and are NOT copied here.
We store accounts and what each user creates: favorites, trips, itinerary items.

    User 1 --- * Favorite          (a user saves many places)
    User 1 --- * Trip              (a user plans many trips)
    Trip 1 --- * TripStop          (a trip visits one or more cities, in order)
    Trip 1 --- * TripItem          (a trip contains many places to visit)
    User 1 --- * Review            (a 1-5 star review of a place OR a city)
    Review 1 --- * ReviewPhoto     (up to 4 photos, stored in the database)

A place is identified by OpenTripMap's id, the "xid" (e.g. "N1234567").
We also keep its name/image/coordinates so lists and maps can be drawn
without calling the API again for every row.

After changing this file:  python reset_db.py   (local, wipes local data).
"""
from datetime import date, datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    # Name shown with the user's reviews (the email is never shown to others).
    display_name = db.Column(db.String(40))

    # Deleting a user deletes their favorites and trips (and, through Trip,
    # the trip items) -> no orphan rows left in the database.
    favorites = db.relationship("Favorite", backref="user",
                                cascade="all, delete-orphan")
    trips = db.relationship("Trip", backref="user",
                            cascade="all, delete-orphan")
    reviews = db.relationship("Review", backref="user",
                              cascade="all, delete-orphan")

    @property
    def public_name(self):
        return self.display_name or "A WanderWise traveller"


class Favorite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    place_xid = db.Column(db.String(50), nullable=False)      # OpenTripMap id
    place_name = db.Column(db.String(255), nullable=False)
    place_image = db.Column(db.String(500))                   # optional URL
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow,
                           nullable=False)

    # The same user cannot save the same place twice.
    __table_args__ = (db.UniqueConstraint("user_id", "place_xid",
                                          name="uniq_user_place"),)


class Trip(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(120), nullable=False)
    # Since multi-destination trips, the real destinations are in TripStop.
    # These columns are kept (no change to the existing table, so no data is
    # lost) and filled from the stops when a trip is saved:
    #   destination = summary label "Rome → Florence → Venice"
    #   dest_lat/lon = first stop; start/end_date = first arrival / last departure
    destination = db.Column(db.String(120), nullable=False)
    dest_lat = db.Column(db.Float)
    dest_lon = db.Column(db.Float)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow,
                           nullable=False)

    # Stops come back in travel order (position 0, 1, 2 ...).
    stops = db.relationship("TripStop", backref="trip",
                            cascade="all, delete-orphan",
                            order_by="TripStop.position")

    # Items come back already sorted: by day, then by time (places without a
    # time after the timed ones), then by the order chosen with the arrows.
    # nulls_last(): places without a day come last on BOTH databases
    # (SQLite would put NULL first, PostgreSQL puts it last).
    items = db.relationship("TripItem", backref="trip",
                            cascade="all, delete-orphan",
                            order_by="(TripItem.visit_date.asc().nulls_last(), "
                                     "TripItem.visit_time.asc().nulls_last(), TripItem.sort_order)")

    # Backstop in the database itself; validators.py checks this first and
    # shows a friendly message.
    __table_args__ = (db.CheckConstraint("end_date >= start_date",
                                         name="trip_dates_order"),)

    # ----- helpers used by the templates (plain Python, NOT columns) -----
    @property
    def days(self):
        """Number of days, counting both the first and the last day."""
        return (self.end_date - self.start_date).days + 1

    @property
    def status(self):
        """'upcoming', 'ongoing' or 'past' compared with today."""
        today = date.today()
        if today < self.start_date:
            return "upcoming"
        if today > self.end_date:
            return "past"
        return "ongoing"

    def stops_on(self, day):
        """The stop(s) of a given day: one city, or two on a travel day
        (leave Rome and arrive in Florence on the same date)."""
        return [s for s in self.stops if s.start_date <= day <= s.end_date]

    def move_options(self):
        """{item id: (can move up, can move down)} for the arrows.
        Places WITH a time are ordered by their time, so only places without
        a time are moved by hand, among the untimed places of the same day."""
        options = {}
        for day, items in self.itinerary():
            untimed = [i for i in items if i.visit_time is None]
            for n, item in enumerate(untimed):
                options[item.id] = (n > 0, n < len(untimed) - 1)
        return options

    def itinerary(self):
        """Items grouped by day for the trip page:
            [(date(2027,1,1), [item, item]), (date(2027,1,2), [item]), (None, [...])]
        Days in order; places without a date ("not scheduled yet") come last."""
        groups = {}
        for item in self.items:              # already sorted by date, then order
            groups.setdefault(item.visit_date, []).append(item)
        dated = sorted((d, items) for d, items in groups.items() if d is not None)
        if None in groups:
            dated.append((None, groups[None]))
        return dated


class TripStop(db.Model):
    """One destination of a trip: Rome from 1 to 3 March, then Florence ..."""
    id = db.Column(db.Integer, primary_key=True)
    trip_id = db.Column(db.Integer, db.ForeignKey("trip.id"), nullable=False)
    position = db.Column(db.Integer, nullable=False)          # 0 = first city
    city = db.Column(db.String(80), nullable=False)
    country = db.Column(db.String(8))                         # "IT", from the API
    lat = db.Column(db.Float)                                 # None if the API was down
    lon = db.Column(db.Float)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("trip_id", "position", name="uniq_trip_stop_position"),
        db.CheckConstraint("end_date >= start_date", name="stop_dates_order"),
    )

    @property
    def days(self):
        return (self.end_date - self.start_date).days + 1


class TripItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    trip_id = db.Column(db.Integer, db.ForeignKey("trip.id"), nullable=False)
    place_xid = db.Column(db.String(50), nullable=False)
    place_name = db.Column(db.String(255), nullable=False)
    place_lat = db.Column(db.Float)                           # for the trip map
    place_lon = db.Column(db.Float)
    visit_date = db.Column(db.Date)                           # optional
    visit_time = db.Column(db.Time)                           # optional, e.g. 09:30
    notes = db.Column(db.String(500))                         # optional
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    # A place appears at most once in the same trip.
    __table_args__ = (db.UniqueConstraint("trip_id", "place_xid",
                                          name="uniq_trip_place"),)


class Review(db.Model):
    """A 1-5 star review, shared with every user.

    target = "place"  -> target_key = the OpenTripMap xid      ("W479475562")
    target = "city"   -> target_key = "<city lower>|<country>" ("rome|IT")
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    target = db.Column(db.String(10), nullable=False)
    target_key = db.Column(db.String(120), nullable=False)
    target_name = db.Column(db.String(255), nullable=False)   # shown in lists
    rating = db.Column(db.Integer, nullable=False)            # 1 to 5 stars
    comment = db.Column(db.String(1000))
    visited_on = db.Column(db.Date)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow,
                           nullable=False)

    photos = db.relationship("ReviewPhoto", backref="review",
                             cascade="all, delete-orphan", order_by="ReviewPhoto.id")

    __table_args__ = (
        # One review per user per place / city (they edit it instead).
        db.UniqueConstraint("user_id", "target", "target_key", name="uniq_user_review"),
        db.CheckConstraint("rating BETWEEN 1 AND 5", name="rating_1_to_5"),
        db.CheckConstraint("target IN ('place', 'city')", name="review_target_kind"),
        db.Index("ix_review_target", "target", "target_key"),
    )


class ReviewPhoto(db.Model):
    """A photo of a review. Kept IN the database, because Render's disk is
    wiped at every deploy. Always a re-encoded JPEG (see photos.py)."""
    id = db.Column(db.Integer, primary_key=True)
    review_id = db.Column(db.Integer, db.ForeignKey("review.id"), nullable=False)
    data = db.Column(db.LargeBinary, nullable=False)      # max 1600 px
    thumb = db.Column(db.LargeBinary, nullable=False)     # max 480 px, for lists
    width = db.Column(db.Integer, nullable=False)
    height = db.Column(db.Integer, nullable=False)
