"""
WanderWise -- travel guide & trip planner (GIN446 team project).

Content comes from external APIs (see api_client.py). The only data stored is
user accounts and their saved data (see models.py). Authentication is
email + password with Flask sessions.

Run locally:   flask run --debug    ->   http://127.0.0.1:5000
"""
import logging
import os
from datetime import date, timedelta
from functools import wraps

from flask import (Flask, render_template, request, redirect, url_for, jsonify,
                   session, flash, abort, g, Response)
from sqlalchemy import func
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect, CSRFError
from sqlalchemy.exc import IntegrityError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash, check_password_hash

from models import db, User, Favorite, Trip, TripStop, TripItem, Review, ReviewPhoto
import photos
from migrations import add_missing_columns, add_stops_to_old_trips
import api_client
from validators import (validate_signup, validate_login, validate_place,
                        validate_search, validate_coords, is_valid_xid,
                        validate_trip, validate_trip_item, validate_item_details,
                        validate_review, city_key, stop_for_place, destination_day_error,
                        clean_place_query)

app = Flask(__name__)

# ---------- configuration ------------------------------------------
# Render sets the RENDER environment variable on every service, so we use it
# to know whether we are live (HTTPS) or on a laptop (plain HTTP).
ON_RENDER = "RENDER" in os.environ

SECRET_KEY = os.environ.get("SECRET_KEY")
if not SECRET_KEY:
    if ON_RENDER:
        # Never run in production with a guessable key: anyone could forge a
        # session cookie and log in as any user.
        raise RuntimeError("SECRET_KEY environment variable is not set.")
    SECRET_KEY = "dev-only-change-me"

app.config.update(
    SECRET_KEY=SECRET_KEY,                 # signs the session cookie + CSRF tokens
    SESSION_COOKIE_HTTPONLY=True,          # JavaScript cannot read the cookie
    SESSION_COOKIE_SAMESITE="Lax",         # not sent on cross-site POSTs
    SESSION_COOKIE_SECURE=ON_RENDER,       # HTTPS only when live (local is HTTP)
    PERMANENT_SESSION_LIFETIME=timedelta(hours=2),  # auto-logout after 2h idle
    MAX_CONTENT_LENGTH=25 * 1024 * 1024,   # whole request (4 photos x 5 MB + form) -> else 413
)


def database_uri():
    """PostgreSQL on Render (DATABASE_URL), else a local SQLite file."""
    url = os.environ.get("DATABASE_URL")
    if url:
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
        return url
    return "sqlite:///" + os.path.abspath("app.db")


app.config["SQLALCHEMY_DATABASE_URI"] = database_uri()
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db.init_app(app)
with app.app_context():
    db.create_all()             # also creates NEW tables (trip_stop ...) on Render
    add_missing_columns()       # new columns in OLD tables (trip_item.visit_time)
    add_stops_to_old_trips()    # one-time: old single-destination trips -> one stop

# CSRF protection: every POST must carry a valid csrf_token (see templates).
csrf = CSRFProtect(app)

# ---------- running behind Render's proxy ----------------------------
# On Render, requests reach Flask through a proxy. ProxyFix reads the
# X-Forwarded-For / X-Forwarded-Proto headers it adds, so request.remote_addr
# is the VISITOR's IP (needed by the rate limiter) and request.scheme is https.
if ON_RENDER:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

# ---------- security logging (A09) -----------------------------------
# Shown in Render's "Logs" tab. Never log passwords, tokens or API keys.
app.logger.setLevel(logging.INFO)

# ---------- rate limiting (A07 brute force, A06 limit resources) ------
# Counts requests per visitor IP. "memory://" = counters kept in this
# process (enough for one small Render instance; resets on restart).
limiter = Limiter(get_remote_address, app=app, storage_uri="memory://")

# A real hash of a random password: used when the email does not exist, so
# a failed login takes the same time either way (no account enumeration by timing).
DUMMY_HASH = generate_password_hash(os.urandom(16).hex())


# ---------- security headers on every response (A02 / A05) -----------
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",          # only our own .js files: no inline or foreign scripts (XSS backstop)
    "style-src 'self'",
    "img-src 'self' data: https:",  # photos (Wikimedia) + map tiles (OpenStreetMap); images cannot run code
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",         # forms can only be sent to our own site
    "frame-ancestors 'none'",     # nobody can put our pages in an <iframe> (clickjacking)
])


@app.after_request
def security_headers(response):
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"      # no guessing of file types
    response.headers["X-Frame-Options"] = "DENY"                # old browsers' frame-ancestors
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if ON_RENDER:   # HTTPS only: "always use HTTPS for this site" (A04)
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# ---------- current user & helpers ---------------------------------
@app.before_request
def load_current_user():
    """Runs before every request: put the logged-in user (or None) in g.user."""
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        user = db.session.get(User, user_id)
        if user is None:          # account was deleted -> drop the stale session
            session.clear()
        else:
            g.user = user


@app.context_processor
def inject_globals():
    """Variables every template can use: the logged-in user, the ids of their
    favorite places, and the category list (for search forms and filters)."""
    # g.get(): an error raised BEFORE load_current_user() ran (for example a
    # 413 "upload too large") still renders its error page instead of crashing.
    user = g.get("user")
    favorite_ids = set()
    if user:
        favorite_ids = {f.place_xid for f in user.favorites}
    return {"current_user": user, "favorite_ids": favorite_ids,
            "categories": api_client.CATEGORIES,
            "today": date.today(),                  # e.g. max date of "When did you go?"
            # error kept by keep_form_error() for ONE form of the next page
            "form_error": session.pop("form_error", None)}


def keep_form_error(key, message, form, field="visit_date"):
    """Like flash(), but the message is shown INSIDE one form (key = that
    form's id, also used as #anchor so the page scrolls to it), and what the
    user had chosen is kept, so nothing is lost and nothing "does nothing".
    field = the box to mark in red ("visit_date" or "visit_time")."""
    session["form_error"] = {
        "key": key, "message": message, "field": field,
        "trip_id": form.get("trip_id", "")[:10],
        "visit_date": form.get("visit_date", "")[:10],
        "visit_time": form.get("visit_time", "")[:5],
        "notes": form.get("notes", "")[:500],
    }


def add_form_id(xid):
    """id of the "add this place" form (place page, ideas page): add-W123."""
    return "add-" + xid if is_valid_xid(xid) else "add-place"


def day_label(trip, day):
    """'Day 2 · Tue 08 Dec · Rome' (the city / cities of that day)."""
    cities = " → ".join(s.city for s in trip.stops_on(day))
    return f"Day {(day - trip.start_date).days + 1} · {day:%a %d %b}" + (f" · {cities}" if cities else "")


def day_choices(trip, lat=None, lon=None):
    """Days offered for a place in "Add to a trip": only the days spent in
    the place's city when we know it, otherwise every day of the trip.
    Returns (the place's destination or None, [(date, label), ...])."""
    stop = stop_for_place(trip.stops, lat, lon)
    first, last = (stop.start_date, stop.end_date) if stop else (trip.start_date, trip.end_date)
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    return stop, [(d, day_label(trip, d)) for d in days]


def time_clash(trip, day, when, except_item=None):
    """The place already planned on `day` at exactly `when` in this trip
    (two places at the same time are not allowed), or None."""
    if day is None or when is None:
        return None
    return next((i for i in trip.items if i is not except_item
                 and i.visit_date == day and i.visit_time == when), None)


def clash_message(trip, other):
    return (f"At {other.visit_time:%H:%M} on {day_label(trip, other.visit_date)} you already have "
            f"“{other.place_name}”. Choose another time.")


def taken_times(trips):
    """For the time menus (app.js disables the times already used):
    {"<trip id>": {"2026-12-16": {"12:30": {"id": 5, "name": "Grand Théâtre"}}}}"""
    taken = {}
    for t in trips:
        for i in t.items:
            if i.visit_date and i.visit_time:
                (taken.setdefault(str(t.id), {}).setdefault(i.visit_date.isoformat(), {})
                 [i.visit_time.strftime("%H:%M")]) = {"id": i.id, "name": i.place_name}
    return taken


def other_trips(trip):
    """My other trips, for the "Switch trip" menu (newest first)."""
    return (Trip.query.filter(Trip.user_id == trip.user_id, Trip.id != trip.id)
            .order_by(Trip.start_date.desc()).limit(20).all())


def my_trips_for_select():
    """The user's trips that are not over yet (choices for "Add to trip")."""
    return (Trip.query.filter_by(user_id=g.user.id)
            .filter(Trip.end_date >= date.today())
            .order_by(Trip.start_date).all())


def login_required(view):
    """Decorator: send visitors to the login page, then back where they were."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in first.")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


@app.template_global()
def back_url():
    """URL for a "← Back" link: the previous page if it was on OUR site
    (and is not this same page), otherwise the home page."""
    ref = request.referrer or ""
    if ref.startswith(request.host_url) and ref != request.url:
        return ref
    return url_for("home")


def safe_next(default_endpoint):
    """Return the 'next' URL only if it is a path on OUR site.

    Without this check, a link like /login?next=https://evil.com would send
    the user to another website after logging in (an "open redirect").
    """
    target = request.values.get("next", "")
    if target.startswith("/") and not target.startswith("//"):
        return target
    return url_for(default_endpoint)


@app.errorhandler(CSRFError)
def handle_csrf_error(e):
    """Missing/expired CSRF token: show a friendly message instead of a raw 400."""
    app.logger.warning("CSRF check failed: %s %s from %s", request.method, request.path,
                       request.remote_addr)
    flash("Your form expired. Please try again.")
    return redirect(request.referrer or url_for("home"))


# ===================================================================
# CONTENT  (search, place details, weather -- data from api_client.py)
# ===================================================================
def map_marker(lat, lon, label, title, url=None, kind="place"):
    """One marker for static/js/map.js (sent to the page as JSON).
    kind "stop" = a trip destination (drawn as a different pin)."""
    return {"lat": lat, "lon": lon, "label": label, "title": title, "url": url, "kind": kind}


def api_error_page(error):
    """External API failed (slow, down, rate-limited): friendly page, HTTP 503."""
    return render_template("error.html", code=503, title="Service unavailable",
                           message=str(error)), 503


@app.route("/")
def home():
    return render_template("home.html", errors={}, form={"city": "", "kind": "all"})


@app.route("/search")
@limiter.limit("30 per minute")         # each search calls 2-3 external APIs
def search():
    """/search?city=Rome&kind=historic&page=2
    Optional: &country=IT (picked from the suggestions) and &q=museum
    (find a place by name INSIDE this city)."""
    errors, form = validate_search(request.args, api_client.CATEGORIES)
    q_error = errors.pop("q", None)           # a bad "find" text: show the city anyway
    if errors:
        return render_template("home.html", errors=errors, form=form), 400

    try:
        city = api_client.find_city(form["city"], form["country"])
        if city is None:
            errors["city"] = f"We could not find a city called \"{form['city']}\"."
            return render_template("home.html", errors=errors, form=form), 404
        result = api_client.list_places(city["lat"], city["lon"],
                                        form["kind"], form["page"], name=form["q"])
    except api_client.ApiError as e:
        return render_template("home.html", form=form,
                               errors={"form": str(e)}), 503

    # Weather is a bonus: if it fails, the attractions are still shown.
    try:
        forecast = api_client.get_forecast(city["lat"], city["lon"])
    except api_client.ApiError:
        forecast = None

    # Numbered markers 1..12 -- the same numbers are shown on the cards
    markers = [map_marker(p["lat"], p["lon"], str(n), p["name"], url_for("place", xid=p["xid"]))
               for n, p in enumerate(result["places"], start=1)]
    return render_template("results.html", city=city, form=form, result=result, q_error=q_error,
                           forecast=forecast, map_data={"markers": markers},
                           city_summary=review_summary("city", city_key(city["name"], city["country"])))


@app.route("/place/<xid>")
@limiter.limit("60 per minute")
def place(xid):
    if not is_valid_xid(xid):
        abort(404)
    try:
        data = api_client.get_place(xid)
    except api_client.ApiError as e:
        return api_error_page(e)
    if data is None:
        abort(404)
    my_trips = my_trips_for_select() if g.user else []
    # For each trip: which of its cities this place is in, and the days to offer
    trip_choices = [(t, *day_choices(t, data["lat"], data["lon"])) for t in my_trips]
    chosen = request.args.get("trip", "")       # coming from a trip: ?trip=<id>
    chosen = int(chosen) if chosen.isdecimal() else None
    # Breadcrumb "My trips › Italy › B Florence › Uffizi" when it is one of MY trips
    crumb = next(((t, stop) for t, stop, _ in trip_choices if t.id == chosen), None)
    map_data = {"markers": [map_marker(data["lat"], data["lon"], "★", data["name"])], "zoom": 16}
    reviews, mine = reviews_for("place", xid)
    return render_template("place.html", place=data, trip_choices=trip_choices, chosen_trip=chosen,
                           taken=taken_times(my_trips),
                           crumb=crumb, letters=STOP_LETTERS,
                           form_id=add_form_id(xid), map_data=map_data,
                           reviews=reviews, mine=mine, summary=review_summary("place", xid))


@app.route("/weather")
@limiter.limit("60 per minute")
def weather():
    """/weather?lat=33.89&lon=35.50&name=Beirut"""
    errors, form = validate_coords(request.args)
    if errors:
        return render_template("error.html", code=400, title="Invalid location",
                               message=" ".join(errors.values())), 400
    try:
        forecast = api_client.get_forecast(form["lat"], form["lon"])
    except api_client.ApiError as e:
        return api_error_page(e)
    label = form["name"] or f"{form['lat']:.2f}, {form['lon']:.2f}"
    return render_template("weather.html", forecast=forecast, label=label)


# ===================================================================
# REVIEWS  (1-5 stars + comment + photos, for a place or a city)
# ===================================================================
@app.route("/api/cities")
@limiter.limit("60 per minute")      # one request per pause while typing
def city_suggestions():
    """/api/cities?q=flor -> JSON for the suggestions under every city box
    (static/js/app.js). A failed lookup still lets the user search by name."""
    text = " ".join(request.args.get("q", "").split())[:80]
    if len(text) < 3 or not all(ch.isalpha() or ch in " -'.," for ch in text):
        return jsonify(cities=[])
    try:
        cities = api_client.suggest_cities(text)
    except api_client.ApiError:
        return jsonify(cities=[]), 503
    for c in cities:
        c["label"] = ", ".join(part for part in (c["name"], c["region"], c["country_name"]) if part)
    return jsonify(cities=cities)


def review_summary(target, key):
    """(average rating, number of reviews) of a place or a city."""
    average, count = (db.session.query(func.avg(Review.rating), func.count(Review.id))
                      .filter_by(target=target, target_key=key).one())
    return (round(float(average), 1) if average else None), count


def reviews_for(target, key):
    """All reviews of a place / city, newest first, mine first if I wrote one."""
    reviews = (Review.query.filter_by(target=target, target_key=key)
               .order_by(Review.updated_at.desc()).all())
    mine = next((r for r in reviews if g.user and r.user_id == g.user.id), None)
    if mine:
        reviews.remove(mine)
        reviews.insert(0, mine)
    return reviews, mine


def save_review(target, key, name, back):
    """Create or update the logged-in user's review from request.form/files.
    Returns a redirect: back to the page, with a message."""
    errors, data = validate_review(request.form)
    review = Review.query.filter_by(user_id=g.user.id, target=target, target_key=key).first()

    # Photos: remove the ticked ones (only from MY review), then add the new ones
    remove_ids = {int(x) for x in request.form.getlist("remove_photo") if x.isdecimal()}
    kept = [p for p in (review.photos if review else []) if p.id not in remove_ids]
    uploads = [f for f in request.files.getlist("photos") if f and f.filename]
    if len(kept) + len(uploads) > photos.MAX_PHOTOS:
        errors["photos"] = f"At most {photos.MAX_PHOTOS} photos per review."
    new_photos = []
    if not errors:
        for upload in uploads:
            try:
                new_photos.append(photos.process_photo(upload))
            except photos.PhotoError as e:
                errors["photos"] = str(e)
                break
    if errors:
        flash("Review not saved: " + " ".join(errors.values()))
        return redirect(back)

    if review is None:
        review = Review(user_id=g.user.id, target=target, target_key=key)
        db.session.add(review)
    review.target_name = name
    review.rating, review.comment, review.visited_on = data["rating"], data["comment"], data["visited_on"]
    review.photos = kept + [ReviewPhoto(data=full, thumb=thumb, width=w, height=h)
                            for full, thumb, w, h in new_photos]
    if data["display_name"]:
        g.user.display_name = data["display_name"]
    try:
        db.session.commit()
    except IntegrityError:                    # double submit: the review already exists
        db.session.rollback()
        flash("Your review was already saved. Edit it below.")
        return redirect(back)
    app.logger.info("Review saved: user %s, %s %s", g.user.id, target, key)
    flash("Thank you! Your review is saved.")
    return redirect(back)


@app.route("/place/<xid>/review", methods=["POST"])
@login_required
@limiter.limit("20 per hour")
def review_place(xid):
    if not is_valid_xid(xid):
        abort(404)
    try:
        data = api_client.get_place(xid)        # the real name, not one sent by the browser
    except api_client.ApiError as e:
        return api_error_page(e)
    if data is None:
        abort(404)
    return save_review("place", xid, data["name"], url_for("place", xid=xid) + "#reviews")


@app.route("/reviews/city", methods=["GET", "POST"])
@limiter.limit("60 per minute")
def city_reviews():
    """/reviews/city?city=Rome : reviews of a destination (reading: everyone;
    writing: logged-in users)."""
    errors, form = validate_search({"city": request.values.get("city", "")}, api_client.CATEGORIES)
    if errors.get("city"):
        abort(404)
    try:
        city = api_client.find_city(form["city"])   # canonical name + country
    except api_client.ApiError as e:
        return api_error_page(e)
    if city is None:
        abort(404)
    key = city_key(city["name"], city["country"])

    if request.method == "POST":
        if g.user is None:
            return redirect(url_for("login", next=request.full_path))
        return save_review("city", key, city["name"],
                           url_for("city_reviews", city=city["name"]) + "#reviews")

    reviews, mine = reviews_for("city", key)
    return render_template("city_reviews.html", city=city, reviews=reviews, mine=mine,
                           summary=review_summary("city", key))


@app.route("/reviews/<int:review_id>/delete", methods=["POST"])
@login_required
def review_delete(review_id):
    review = db.get_or_404(Review, review_id)
    if review.user_id != g.user.id:              # only the author (A01)
        abort(403)
    target, key, name = review.target, review.target_key, review.target_name
    db.session.delete(review)                    # cascade deletes its photos
    db.session.commit()
    flash("Your review was deleted.")
    if target == "place":
        return redirect(url_for("place", xid=key) + "#reviews")
    return redirect(url_for("city_reviews", city=name) + "#reviews")


@app.route("/photos/<int:photo_id>")
@app.route("/photos/<int:photo_id>/thumb", endpoint="photo_thumb")
def photo(photo_id):
    """Serve a review photo. Always a JPEG we produced ourselves (photos.py)."""
    picture = db.get_or_404(ReviewPhoto, photo_id)
    body = picture.thumb if request.endpoint == "photo_thumb" else picture.data
    response = Response(body, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response



# ---------- error pages ----------------------------------------------
@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, title="Page not found",
                           message="The page or place you asked for does not exist."), 404


@app.errorhandler(403)
def forbidden(e):
    user = g.get("user")
    app.logger.warning("403 access denied: user %s tried %s %s", user.id if user else None,
                       request.method, request.path)
    return render_template("error.html", code=403, title="Not allowed",
                           message="This page belongs to another account."), 403


@app.errorhandler(400)
def bad_request(e):
    return render_template("error.html", code=400, title="Bad request",
                           message="The request was not valid."), 400


@app.errorhandler(413)
def too_large(e):
    return render_template("error.html", code=413, title="Upload too large",
                           message="Photos: at most 4 per review and 5 MB each."), 413


@app.errorhandler(429)
def too_many_requests(e):
    app.logger.warning("Rate limit hit: %s %s from %s (%s)", request.method, request.path,
                       request.remote_addr, e.description)
    return render_template("error.html", code=429, title="Too many requests",
                           message="You tried too many times. Please wait a minute and try again."), 429


@app.errorhandler(500)
def server_error(e):
    db.session.rollback()       # a failed DB operation must not break the next request
    app.logger.error("500 on %s %s: %s", request.method, request.path,
                     getattr(e, "original_exception", e))
    return render_template("error.html", code=500, title="Something went wrong",
                           message="An unexpected error happened. Please try again."), 500


# ===================================================================
# AUTHENTICATION  (sign-up, log-in, log-out, sessions)
# ===================================================================
@app.route("/signup", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])      # account-creation spam
def signup():
    if g.user:                                   # already logged in
        return redirect(url_for("home"))

    if request.method == "POST":
        errors, email = validate_signup(request.form)

        # Reject an email that is already registered.
        if not errors and User.query.filter_by(email=email).first():
            errors["email"] = "An account with this email already exists."

        if errors:
            # Re-show the form with the messages; keep the email, never the password.
            return render_template("signup.html", errors=errors,
                                   data={"email": email}), 400

        user = User(email=email,
                    password_hash=generate_password_hash(request.form["password"]))
        try:
            db.session.add(user)
            db.session.commit()
        except IntegrityError:
            # Two sign-ups with the same email at the same moment: the UNIQUE
            # constraint on User.email catches it. Undo and report it.
            db.session.rollback()
            errors["email"] = "An account with this email already exists."
            return render_template("signup.html", errors=errors,
                                   data={"email": email}), 400

        session.clear()                          # start a fresh session
        session["user_id"] = user.id
        session.permanent = True                 # use PERMANENT_SESSION_LIFETIME
        app.logger.info("New account %s from %s", user.id, request.remote_addr)
        flash("Welcome to WanderWise! Your account was created.")
        return redirect(url_for("home"))

    return render_template("signup.html", errors={}, data={})


@app.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])     # brute force: 6th try in a minute -> 429
def login():
    if g.user:
        return redirect(url_for("home"))

    if request.method == "POST":
        errors, email = validate_login(request.form)
        if errors:
            return render_template("login.html", errors=errors,
                                   data={"email": email}), 400

        user = User.query.filter_by(email=email).first()
        # Always run ONE password check, even for an unknown email (against
        # DUMMY_HASH), so both cases take the same time. Same message for
        # both, so an attacker cannot learn which emails have accounts.
        password_ok = check_password_hash(user.password_hash if user else DUMMY_HASH,
                                          request.form["password"])
        if user is None or not password_ok:
            app.logger.warning("Failed login for %s from %s", email, request.remote_addr)
            return render_template(
                "login.html", data={"email": email},
                errors={"form": "Email or password is incorrect."}), 401

        session.clear()                          # prevents session fixation
        session["user_id"] = user.id
        session.permanent = True
        app.logger.info("Login: user %s from %s", user.id, request.remote_addr)
        flash("Logged in successfully.")
        return redirect(safe_next("home"))

    return render_template("login.html", errors={}, data={})


@app.route("/logout", methods=["POST"])          # POST + CSRF token (Week 9)
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("home"))


# ---------- favorites (login required) -----------------------------
@app.route("/favorites")
@login_required
def favorites():
    items = (Favorite.query.filter_by(user_id=g.user.id)
             .order_by(Favorite.created_at.desc())      # newest first
             .all())
    return render_template("favorites.html", favorites=items)


@app.route("/favorites/add", methods=["POST"])
@login_required
def favorites_add():
    errors, place = validate_place(request.form)
    if errors:
        flash("Could not save this place: " + " ".join(errors.values()))
        return redirect(safe_next("favorites"))

    try:
        db.session.add(Favorite(user_id=g.user.id,
                                place_xid=place["place_xid"],
                                place_name=place["place_name"],
                                place_image=place["place_image"]))
        db.session.commit()
        flash(f"Saved \"{place['place_name']}\" to favorites.")
    except IntegrityError:
        # UNIQUE (user_id, place_xid) -> it is already saved.
        db.session.rollback()
        flash("Already in your favorites.")
    return redirect(safe_next("favorites"))


@app.route("/favorites/remove", methods=["POST"])
@login_required
def favorites_remove():
    xid = request.form.get("place_xid", "").strip()
    # Filtering by user_id too = ownership check: you can only remove YOUR rows.
    fav = Favorite.query.filter_by(user_id=g.user.id, place_xid=xid).first()
    if fav:
        db.session.delete(fav)
        db.session.commit()
        flash("Removed from favorites.")
    else:
        flash("That place is not in your favorites.")
    return redirect(safe_next("favorites"))


# ===================================================================
# TRIPS & ITINERARY  (login required + ownership check on every trip)
# ===================================================================
def get_own_trip(trip_id):
    """Load a trip by id and make sure it belongs to the logged-in user.

    1. db.get_or_404  -> the row exists, otherwise 404 Not Found.
    2. owner check    -> it is YOURS, otherwise 403 Forbidden.
    Without step 2, changing the id in the URL (/trips/7 -> /trips/8) would
    show or change someone else's trip: an IDOR bug (Week 10).
    """
    trip = db.get_or_404(Trip, trip_id)
    if trip.user_id != g.user.id:
        abort(403)
    return trip


def get_own_item(trip, item_id):
    """An itinerary item that belongs to THIS trip (else 404)."""
    return db.first_or_404(db.select(TripItem).filter_by(id=item_id, trip_id=trip.id))


STOP_LETTERS = "ABCDEFGHIJ"          # stop A, B, C ... (max 10 stops)


def locate_stops(stops, previous=()):
    """Find the coordinates and country of each stop (for weather and maps).

    `stops` = the dicts from validate_trip(); `previous` = the trip's stops
    before an edit: a city already located is reused, with no API call.
    Returns the errors {"stop-<row>": message} for cities that do not exist.
    If the API is down the stop is still saved, just without coordinates.
    """
    known = {s.city.lower(): s for s in previous if s.lat is not None}
    errors = {}
    for stop in stops:
        hint = stop.get("country_hint") or None        # from a suggestion: "IT"
        old = known.get(stop["city"].lower())
        if old and (hint is None or hint == old.country):
            stop.update(lat=old.lat, lon=old.lon, country=old.country)
            continue
        try:
            city = api_client.find_city(stop["city"], hint)
        except api_client.ApiError:
            stop.update(lat=None, lon=None, country=None)
            continue
        if city is None:
            errors[f"stop-{stop['row']}"] = f"We could not find a city called \"{stop['city']}\"."
        else:
            stop.update(lat=city["lat"], lon=city["lon"], country=city["country"])
    return errors


def save_stops(trip, data):
    """Write the validated title and stops into the trip (not committed yet)."""
    trip.title = data["title"]
    # Remove the old stops FIRST and flush, so that the new stop number 0 does
    # not clash with the old one (UNIQUE trip_id + position).
    trip.stops.clear()                      # delete-orphan: the rows are deleted
    db.session.flush()
    for position, stop in enumerate(data["stops"]):
        trip.stops.append(TripStop(position=position, city=stop["city"],
                                   country=stop["country"], lat=stop["lat"], lon=stop["lon"],
                                   start_date=stop["start_date"], end_date=stop["end_date"]))
    # Summary columns kept on Trip (lists, old code): see models.py
    label = " → ".join(stop["city"] for stop in data["stops"])
    trip.destination = label if len(label) <= 120 else label[:119] + "…"
    trip.dest_lat, trip.dest_lon = data["stops"][0]["lat"], data["stops"][0]["lon"]
    trip.start_date, trip.end_date = data["start_date"], data["end_date"]


def form_rows(form=None, errors=None, trip=None, first_city=""):
    """The destination rows to show in the trip form: what was just typed
    (after an error), the trip's stops (edit), or one row (new trip)."""
    errors = errors or {}
    if form is not None:
        cities, starts, ends = (form.getlist("stop_city"), form.getlist("stop_start"),
                                form.getlist("stop_end"))
        countries = form.getlist("stop_country")
        rows = [{"city": cities[i] if i < len(cities) else "",
                 "country": countries[i] if i < len(countries) else "",
                 "start": starts[i] if i < len(starts) else "",
                 "end": ends[i] if i < len(ends) else "",
                 "error": errors.get(f"stop-{i}")}
                for i in range(max(len(cities), len(starts), len(ends)))]
    elif trip is not None:
        rows = [{"city": s.city, "country": s.country or "", "start": s.start_date.isoformat(),
                 "end": s.end_date.isoformat(), "error": None} for s in trip.stops]
    else:
        rows = [{"city": first_city, "country": "", "start": "", "end": "", "error": None}]
    return rows or [{"city": "", "country": "", "start": "", "end": "", "error": None}]


@app.route("/trips")
@login_required
def trips():
    mine = Trip.query.filter_by(user_id=g.user.id)
    today = date.today()
    upcoming = mine.filter(Trip.end_date >= today).order_by(Trip.start_date).all()       # soonest first
    past = mine.filter(Trip.end_date < today).order_by(Trip.start_date.desc()).all()     # most recent first
    return render_template("trips.html", upcoming=upcoming, past=past)


@app.route("/trips/new", methods=["GET", "POST"])
@login_required
def trip_new():
    if request.method == "POST":
        errors, data = validate_trip(request.form)
        if not errors:
            errors = locate_stops(data["stops"])          # unknown city -> error
        if errors:
            return render_template("trip_form.html", trip=None, errors=errors,
                                   title=request.form.get("title", ""),
                                   rows=form_rows(request.form, errors),
                                   next=request.form.get("next", "")), 400

        trip = Trip(user_id=g.user.id)
        save_stops(trip, data)
        db.session.add(trip)
        db.session.commit()
        flash(f"Trip \"{trip.title}\" created.")
        # Came from a place page ("create a trip first")? Go back there.
        if request.form.get("next"):
            return redirect(safe_next("trips"))
        return redirect(url_for("trip_detail", trip_id=trip.id))

    # Pre-fill the first destination when coming from a search (?destination=Rome)
    return render_template("trip_form.html", trip=None, errors={}, title="",
                           rows=form_rows(first_city=request.args.get("destination", "")[:80]),
                           next=request.args.get("next", ""))


def forecast_window(stop):
    """True if some day of this stop is inside the 7-day forecast."""
    today = date.today()
    return stop.end_date >= today and stop.start_date <= today + timedelta(days=6)


@app.route("/trips/<int:trip_id>")
@login_required
def trip_detail(trip_id):
    trip = get_own_trip(trip_id)

    # Weather: one forecast per destination whose dates are in the next 7 days
    weather = []
    for stop in trip.stops:
        if stop.lat is not None and forecast_window(stop):
            try:
                weather.append((stop, api_client.get_forecast(stop.lat, stop.lon)))
            except api_client.ApiError:
                pass                          # weather is optional

    # Map: a letter pin per destination (A, B, C ...) joined by the route,
    # and a numbered pin per planned place. The SAME numbers are in the list.
    markers, route = [], []
    for stop in trip.stops:
        if stop.lat is not None:
            letter = STOP_LETTERS[stop.position]
            markers.append(map_marker(stop.lat, stop.lon, letter,
                                      f"{letter} · {stop.city}", url_for("search", city=stop.city),
                                      kind="stop"))
            route.append([stop.lat, stop.lon])
    numbers = {}
    for day, items in trip.itinerary():
        for item in items:
            numbers[item.id] = len(numbers) + 1
            if item.place_lat is not None and item.place_lon is not None:
                markers.append(map_marker(item.place_lat, item.place_lon, str(numbers[item.id]),
                                          item.place_name, url_for("place", xid=item.place_xid)))
    return render_template("trip.html", trip=trip, weather=weather, numbers=numbers,
                           moves=trip.move_options(), today=date.today(),
                           letters=STOP_LETTERS, other_trips=other_trips(trip),
                           taken=taken_times([trip]),
                           # "Edit day" menu of each place: that city's days (or all days)
                           item_days={i.id: day_choices(trip, i.place_lat, i.place_lon)[1]
                                      for i in trip.items},
                           map_data={"markers": markers, "route": route if len(route) > 1 else []})


@app.route("/trips/<int:trip_id>/stops/<int:position>/ideas")
@login_required
@limiter.limit("60 per minute")
def trip_ideas(trip_id, position):
    """Suggested activities for ONE destination of my trip: the most popular
    attractions around that city, each with a quick "Add to my plan" form."""
    trip = get_own_trip(trip_id)
    stop = next((s for s in trip.stops if s.position == position), None)
    if stop is None:
        abort(404)
    kind = request.args.get("kind", "all")
    page = request.args.get("page", "1")
    if kind not in api_client.CATEGORIES:
        kind = "all"
    page = int(page) if page.isdecimal() and 1 <= int(page) <= 100 else 1
    q, q_error = clean_place_query(request.args.get("q", ""))   # "Find a place in Rome"
    if q_error:
        q = ""

    result, problem = None, None
    if stop.lat is None:
        problem = (f"We don't know where {stop.city} is yet (the map service was down when "
                   f"the trip was saved). Edit and save the trip to try again.")
    else:
        try:
            # Around THIS destination's coordinates: the search can never
            # jump to another city with the same name.
            result = api_client.list_places(stop.lat, stop.lon, kind, page, name=q)
        except api_client.ApiError as e:
            problem = str(e)

    # The days of this destination, for the "which day?" menu of each idea
    stop_days = [(d, day_label(trip, d)) for d in
                 (stop.start_date + timedelta(days=n) for n in range(stop.days))]
    planned = {i.place_xid for i in trip.items}
    return render_template("ideas.html", trip=trip, stop=stop, letter=STOP_LETTERS[stop.position],
                           result=result, problem=problem, kind=kind, stop_days=stop_days,
                           q=q, q_error=q_error, taken=taken_times([trip]),
                           planned=planned, letters=STOP_LETTERS, other_trips=other_trips(trip))


@app.route("/trips/<int:trip_id>/edit", methods=["GET", "POST"])
@login_required
def trip_edit(trip_id):
    trip = get_own_trip(trip_id)
    if request.method == "POST":
        errors, data = validate_trip(request.form)
        if not errors:
            errors = locate_stops(data["stops"], previous=trip.stops)   # reuse known cities
        if errors:
            return render_template("trip_form.html", trip=trip, errors=errors,
                                   title=request.form.get("title", ""),
                                   rows=form_rows(request.form, errors), next=""), 400

        save_stops(trip, data)
        # Places planned on a day that is no longer in the trip -> unscheduled
        moved = 0
        for item in trip.items:
            if item.visit_date and not trip.start_date <= item.visit_date <= trip.end_date:
                item.visit_date = None
                moved += 1
        db.session.commit()
        flash("Trip updated." + (f" {moved} place(s) moved to \"Not scheduled yet\"." if moved else ""))
        return redirect(url_for("trip_detail", trip_id=trip.id))

    return render_template("trip_form.html", trip=trip, errors={}, title=trip.title,
                           rows=form_rows(trip=trip), next="")


@app.route("/trips/<int:trip_id>/delete", methods=["POST"])
@login_required
def trip_delete(trip_id):
    trip = get_own_trip(trip_id)
    title = trip.title               # read it BEFORE deleting (the row is gone after commit)
    db.session.delete(trip)          # cascade also deletes its items
    db.session.commit()
    flash(f"Trip \"{title}\" deleted.")
    return redirect(url_for("trips"))


# ---------- itinerary items ------------------------------------------
@app.route("/trips/items/add", methods=["POST"])
@login_required
def trip_item_add():
    """From a place page or an ideas page: add the place to one of MY trips.
    Error   -> back to the SAME form, scrolled to it, message inside it.
    Success -> to the trip page, scrolled to the new place."""
    form_id = add_form_id(request.form.get("place_xid", ""))
    back = safe_next("trips") + "#" + form_id

    trip_id = request.form.get("trip_id", "")
    if not trip_id.isdecimal():
        keep_form_error(form_id, "Choose a trip.", request.form)
        return redirect(back)
    trip = get_own_trip(int(trip_id))          # someone else's trip id -> 403

    errors, item = validate_trip_item(request.form, trip)
    if not errors:
        # Which city is this place in? Its day must be one of that city's days.
        stop = stop_for_place(trip.stops, item["place_lat"], item["place_lon"],
                              request.form.get("stop", ""))
        problem = destination_day_error(item["place_name"], item["visit_date"], stop)
        if problem:
            errors["visit_date"] = problem
    if not errors:
        other = time_clash(trip, item["visit_date"], item["visit_time"])
        if other and other.place_xid != item["place_xid"]:
            errors["visit_time"] = clash_message(trip, other)
    if errors:
        keep_form_error(form_id, "Not added. " + " ".join(errors.values()), request.form,
                        field="visit_time" if "visit_time" in errors else "visit_date")
        return redirect(back)

    existing = next((i for i in trip.items if i.place_xid == item["place_xid"]), None)
    if existing:                                # already planned: show where it is
        flash(f"“{item['place_name']}” is already in this trip (highlighted below).")
        return redirect(url_for("trip_detail", trip_id=trip.id) + f"#item-{existing.id}")

    last = max((i.sort_order for i in trip.items), default=-1)
    new = TripItem(trip_id=trip.id, sort_order=last + 1,
                   place_xid=item["place_xid"], place_name=item["place_name"],
                   place_lat=item["place_lat"], place_lon=item["place_lon"],
                   visit_date=item["visit_date"], visit_time=item["visit_time"],
                   notes=item["notes"])
    try:
        db.session.add(new)
        db.session.commit()
    except IntegrityError:
        # UNIQUE (trip_id, place_xid): added at the same moment in another tab
        db.session.rollback()
        flash(f"“{item['place_name']}” is already in this trip.")
        return redirect(url_for("trip_detail", trip_id=trip.id))

    when = day_label(trip, new.visit_date) if new.visit_date else "Not scheduled yet"
    if new.visit_time:
        when += f" at {new.visit_time:%H:%M}"
    flash(f"Added “{new.place_name}”: {when}.")
    return redirect(url_for("trip_detail", trip_id=trip.id) + f"#item-{new.id}")


@app.route("/trips/<int:trip_id>/items/<int:item_id>/update", methods=["POST"])
@login_required
def trip_item_update(trip_id, item_id):
    trip = get_own_trip(trip_id)
    item = get_own_item(trip, item_id)
    errors, details = validate_item_details(request.form, trip)
    if not errors:                       # same city rule as when adding
        problem = destination_day_error(item.place_name, details["visit_date"],
                                        stop_for_place(trip.stops, item.place_lat, item.place_lon))
        if problem:
            errors["visit_date"] = problem
    # Same time as another place: refused -- but only if the day or time
    # CHANGED (an old clash does not block saving new notes)
    moved = (details.get("visit_date"), details.get("visit_time")) != (item.visit_date, item.visit_time)
    if not errors and moved:
        other = time_clash(trip, details["visit_date"], details["visit_time"], except_item=item)
        if other:
            errors["visit_time"] = clash_message(trip, other)
    if errors:                           # shown inside this place's edit box
        keep_form_error(f"item-{item.id}", "Not saved. " + " ".join(errors.values()), request.form,
                        field="visit_time" if "visit_time" in errors else "visit_date")
    else:
        item.visit_date, item.visit_time = details["visit_date"], details["visit_time"]
        item.notes = details["notes"]
        db.session.commit()
        flash(f"Updated \"{item.place_name}\".")
    return redirect(url_for("trip_detail", trip_id=trip.id) + f"#item-{item.id}")


@app.route("/trips/<int:trip_id>/items/<int:item_id>/move", methods=["POST"])
@login_required
def trip_item_move(trip_id, item_id):
    """Move a place up or down inside its day."""
    trip = get_own_trip(trip_id)
    item = get_own_item(trip, item_id)
    direction = request.form.get("direction")
    if direction not in ("up", "down"):
        abort(400)

    if item.visit_time is not None:              # timed places follow their time
        return redirect(url_for("trip_detail", trip_id=trip.id) + f"#item-{item.id}")
    same_day = [i for i in trip.items
                if i.visit_date == item.visit_date and i.visit_time is None]
    for position, i in enumerate(same_day):     # renumber 0, 1, 2 ... first
        i.sort_order = position
    index = same_day.index(item)
    other = index - 1 if direction == "up" else index + 1
    if 0 <= other < len(same_day):              # swap with the neighbour
        same_day[index].sort_order, same_day[other].sort_order = other, index
    db.session.commit()
    if 0 <= other < len(same_day):
        flash(f"Moved ‘{item.place_name}’ {direction}.")
    return redirect(url_for("trip_detail", trip_id=trip.id) + f"#item-{item.id}")


@app.route("/trips/<int:trip_id>/items/<int:item_id>/delete", methods=["POST"])
@login_required
def trip_item_delete(trip_id, item_id):
    trip = get_own_trip(trip_id)
    item = get_own_item(trip, item_id)
    name = item.place_name           # read it BEFORE deleting
    db.session.delete(item)
    db.session.commit()
    flash(f"Removed \"{name}\" from this trip.")
    return redirect(url_for("trip_detail", trip_id=trip.id))


if __name__ == "__main__":
    # Debug ONLY when asked for (FLASK_DEBUG=1), never hard-coded (A02):
    # the debugger lets anyone who sees an error page run Python code.
    # Render starts the app with gunicorn and never runs this block.
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
