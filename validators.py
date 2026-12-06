"""Server-side validation (the Week 8 skill).

Every function takes the submitted form (request.form) and returns
(errors, cleaned_value). `errors` is a dict {field_name: message}; an empty dict
means the input is valid. The browser's own checks (type="email", required...)
can be bypassed with curl / Thunder Client, so the SERVER always re-checks.
"""
import math
import re
from datetime import date, datetime

# something@domain.tld  (simple on purpose: the real test is the user logging in)
EMAIL = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")

EMAIL_MAX = 255        # matches User.email = db.String(255) in models.py
PASSWORD_MIN = 8
PASSWORD_MAX = 128     # very long inputs make hashing slow -> cap them


def validate_signup(form):
    errors = {}
    email = form.get("email", "").strip().lower()
    password = form.get("password", "")
    confirm = form.get("confirm", "")

    # 1. Email: required, max length, valid format
    if email == "":
        errors["email"] = "Email is required."
    elif len(email) > EMAIL_MAX:
        errors["email"] = "Email is too long."
    elif not EMAIL.match(email):
        errors["email"] = "Enter a valid email address."

    # 2. Password: required, length range, at least one letter and one digit
    if password == "":
        errors["password"] = "Password is required."
    elif len(password) < PASSWORD_MIN:
        errors["password"] = f"Password must be at least {PASSWORD_MIN} characters."
    elif len(password) > PASSWORD_MAX:
        errors["password"] = f"Password must be at most {PASSWORD_MAX} characters."
    elif not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        errors["password"] = "Password must contain at least one letter and one number."

    # 3. Confirmation: required and must match
    if confirm == "":
        errors["confirm"] = "Please confirm your password."
    elif confirm != password:
        errors["confirm"] = "Passwords do not match."

    return errors, email


def validate_login(form):
    errors = {}
    email = form.get("email", "").strip().lower()
    password = form.get("password", "")
    if email == "":
        errors["email"] = "Email is required."
    if password == "":
        errors["password"] = "Password is required."
    return errors, email


# ---------- places (favorites, and trip items later) ---------------
# OpenTripMap xids are letters/digits, e.g. "N2451418410", "W123456", "Q90".
XID = re.compile(r"^[A-Za-z0-9]{1,50}$")
HTTPS_URL = re.compile(r"^https://[^\s\"'<>]{1,490}$")
PLACE_NAME_MAX = 255


def validate_place(form):
    """Check the place fields sent by a 'Save' form (hidden inputs).

    Hidden inputs are NOT safe: anyone can change them with DevTools or curl,
    so every value is checked here before it reaches the database.
    """
    errors = {}
    xid = form.get("place_xid", "").strip()
    name = form.get("place_name", "").strip()
    image = form.get("place_image", "").strip()

    if not XID.match(xid):
        errors["place_xid"] = "Invalid place id."

    if name == "":
        errors["place_name"] = "Place name is missing."
    elif len(name) > PLACE_NAME_MAX:
        name = name[:PLACE_NAME_MAX]          # very long API names: shorten

    if image != "" and not HTTPS_URL.match(image):
        image = ""                            # bad image URL: just drop it

    return errors, {"place_xid": xid, "place_name": name, "place_image": image}


# ---------- search / weather (query-string input: GET ?city=...&kind=...) ----------
CITY_MIN, CITY_MAX = 2, 80
CITY_CHARS = " -'.,"        # besides letters: "Rio de Janeiro", "Saint-Malo", "Ta' Xbiex"
PAGE_MAX = 100
QUERY_MAX = 60                  # "find a place in this city" box
QUERY_CHARS = " -'.,&()"


def clean_country(text):
    """Optional 2-letter country code from a city suggestion ("IT"), else ""."""
    text = (text or "").strip().upper()
    return text if len(text) == 2 and text.isascii() and text.isalpha() else ""


def clean_place_query(text):
    """The "Find a place in <city>" box. Returns (query, error or None).
    Empty = no filter. Letters (any language), digits and a few symbols."""
    query = " ".join((text or "").split())
    if query == "":
        return "", None
    if len(query) > QUERY_MAX:
        return query[:QUERY_MAX], f"Keep it under {QUERY_MAX} characters."
    if not all(ch.isalnum() or ch in QUERY_CHARS for ch in query):
        return "", "Use letters, numbers, spaces and - ' . , & ( ) only."
    return query, None


def validate_search(args, categories):
    """Check /search?city=...&kind=...&page=...

    `categories` = api_client.CATEGORIES (the only allowed kind values).
    Optional: country=IT (chosen from the suggestions: the exact city) and
    q=museum (find places by name INSIDE this city).
    Returns (errors, {"city", "kind", "page", "country", "q"}).
    """
    errors = {}
    city = " ".join(args.get("city", "").split())      # trim + collapse spaces
    kind = args.get("kind", "all").strip() or "all"
    page_text = args.get("page", "1").strip() or "1"

    # City: required, length range, only letters (any language) + a few symbols
    if city == "":
        errors["city"] = "Please enter a city."
    elif not CITY_MIN <= len(city) <= CITY_MAX:
        errors["city"] = f"City name must be {CITY_MIN} to {CITY_MAX} characters."
    elif not all(ch.isalpha() or ch in CITY_CHARS for ch in city):
        errors["city"] = "City name can only contain letters, spaces and - ' . ,"

    # Category: must be one of OUR keys (never sent to the API unchecked)
    if kind not in categories:
        errors["kind"] = "Unknown category."

    # Page: whole number between 1 and PAGE_MAX
    page = 1
    # isdecimal(), not isdigit(): "²".isdigit() is True but int("²") crashes
    if not page_text.isdecimal() or not 1 <= int(page_text) <= PAGE_MAX:
        errors["page"] = "Invalid page number."
    else:
        page = int(page_text)

    query, problem = clean_place_query(args.get("q", ""))
    if problem:
        errors["q"] = problem
    return errors, {"city": city, "kind": kind, "page": page,
                    "country": clean_country(args.get("country", "")), "q": query}


def _number(text, low, high):
    """'33.89' -> 33.89 if it is a real number in [low, high], else None."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if value != value or not low <= value <= high:      # value != value -> NaN
        return None
    return value


def validate_coords(args):
    """Check ?lat=...&lon=...(&name=...) for the weather page."""
    errors = {}
    lat = _number(args.get("lat"), -90, 90)
    lon = _number(args.get("lon"), -180, 180)
    if lat is None:
        errors["lat"] = "Latitude must be a number between -90 and 90."
    if lon is None:
        errors["lon"] = "Longitude must be a number between -180 and 180."
    name = " ".join(args.get("name", "").split())[:80]  # optional label, shortened
    return errors, {"lat": lat, "lon": lon, "name": name}


def is_valid_xid(xid):
    """OpenTripMap place id in a URL like /place/<xid>."""
    return bool(XID.match(xid or ""))


# ---------- trips & itinerary items ----------------------------------------
TRIP_TITLE_MAX = 120
TRIP_MAX_DAYS = 60          # a longer "trip" is almost certainly a typo
NOTES_MAX = 500


def parse_date(text):
    """'2027-01-05' (what <input type="date"> sends) -> date, or None if invalid."""
    try:
        d = date.fromisoformat((text or "").strip())
    except ValueError:
        return None
    return d if 2000 <= d.year <= 2100 else None


TRIP_MAX_STOPS = 10


def _clean_city(text):
    """Return (city, error) using the same rule as the search box."""
    city = " ".join((text or "").split())
    if city == "":
        return city, "Enter a city."
    if not CITY_MIN <= len(city) <= CITY_MAX:
        return city, f"City must be {CITY_MIN} to {CITY_MAX} characters."
    if not all(ch.isalpha() or ch in CITY_CHARS for ch in city):
        return city, "City can only contain letters, spaces and - ' . ,"
    return city, None


def validate_trip(form):
    """New/edit trip form: a title + one row per destination (stop).

    The form sends the rows as repeated fields, read with getlist():
        stop_city=Rome      stop_start=2027-03-01  stop_end=2027-03-03
        stop_city=Florence  stop_start=2027-03-03  stop_end=2027-03-06
    Completely empty rows are ignored. Errors about one row are stored under
    "stop-<row number>" so the template shows them next to that row.
    """
    errors = {}
    title = " ".join(form.get("title", "").split())
    if title == "":
        errors["title"] = "Give your trip a title."
    elif len(title) > TRIP_TITLE_MAX:
        errors["title"] = f"Title must be at most {TRIP_TITLE_MAX} characters."

    cities = form.getlist("stop_city")
    starts = form.getlist("stop_start")
    ends = form.getlist("stop_end")
    countries = form.getlist("stop_country")   # hidden, filled by a city suggestion
    rows = max(len(cities), len(starts), len(ends))

    stops = []
    for row in range(rows):
        city_text = cities[row] if row < len(cities) else ""
        start_text = starts[row] if row < len(starts) else ""
        end_text = ends[row] if row < len(ends) else ""
        if not (city_text.strip() or start_text.strip() or end_text.strip()):
            continue                                   # empty row: ignore

        city, problem = _clean_city(city_text)
        start, end = parse_date(start_text), parse_date(end_text)
        if problem is None and start is None:
            problem = "Choose a valid arrival date."
        if problem is None and end is None:
            problem = "Choose a valid departure date."
        if problem is None and end < start:
            problem = "Departure cannot be before arrival."
        # Travel order: arrive on or after the day you leave the previous city
        # (the same day is allowed: a travel day).
        if problem is None and stops and stops[-1]["end_date"] and start < stops[-1]["end_date"]:
            prev = stops[-1]
            problem = (f"Arrive on or after {prev['end_date']:%d %b} "
                       f"(the day you leave {prev['city']}).")
        if problem:
            errors[f"stop-{row}"] = problem
        country = clean_country(countries[row]) if row < len(countries) else ""
        stops.append({"row": row, "city": city, "start_date": start, "end_date": end,
                      "country_hint": country})

    if not stops:
        errors["stops"] = "Add at least one destination."
    elif len(stops) > TRIP_MAX_STOPS:
        errors["stops"] = f"A trip can have at most {TRIP_MAX_STOPS} destinations."

    trip_start = trip_end = None
    if stops and not any(k.startswith("stop") for k in errors):
        trip_start, trip_end = stops[0]["start_date"], stops[-1]["end_date"]
        if (trip_end - trip_start).days + 1 > TRIP_MAX_DAYS:
            errors["stops"] = f"A trip can last at most {TRIP_MAX_DAYS} days in total."

    return errors, {"title": title, "stops": stops,
                    "start_date": trip_start, "end_date": trip_end}


def validate_item_details(form, trip):
    """Visit date (optional, must be inside the trip), visit time (optional,
    needs a date) and notes (optional)."""
    errors = {}
    visit_text = form.get("visit_date", "").strip()
    time_text = form.get("visit_time", "").strip()
    visit_time = None
    if time_text:
        try:                                  # <input type="time"> sends "09:30"
            visit_time = datetime.strptime(time_text, "%H:%M").time()
        except ValueError:
            errors["visit_time"] = "Invalid time (use hh:mm)."
        if visit_time and not visit_text:
            errors["visit_time"] = "Choose a day for this time."
    notes = form.get("notes", "").strip()
    visit = None

    if visit_text:
        visit = parse_date(visit_text)
        if visit is None:
            errors["visit_date"] = "Invalid visit date."
        elif not trip.start_date <= visit <= trip.end_date:
            errors["visit_date"] = (f"The visit date must be between "
                                    f"{trip.start_date:%d %b} and {trip.end_date:%d %b %Y}.")
    if len(notes) > NOTES_MAX:
        errors["notes"] = f"Notes must be at most {NOTES_MAX} characters."

    return errors, {"visit_date": visit, "visit_time": visit_time, "notes": notes or None}


def validate_trip_item(form, trip):
    """'Add to trip' form = place fields (hidden) + visit date + notes."""
    errors, place = validate_place(form)
    details_errors, details = validate_item_details(form, trip)
    errors.update(details_errors)
    # Coordinates are optional (only used to draw the trip map)
    place["place_lat"] = _number(form.get("place_lat"), -90, 90)
    place["place_lon"] = _number(form.get("place_lon"), -180, 180)
    place.pop("place_image", None)               # trip items do not store images
    place.update(details)
    return errors, place


# ---------- which destination is a place in? (multi-destination trips) ----------
NEAR_KM = 50          # a place up to 50 km from a city belongs to that city


def distance_km(lat1, lon1, lat2, lon2):
    """Distance on the Earth's surface (haversine formula), in km."""
    lat1, lon1, lat2, lon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    a = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * math.asin(math.sqrt(a))


def stop_for_place(stops, lat, lon, position=""):
    """The destination (TripStop) a place belongs to, or None.
    1. The form says it (hidden "stop" field on the ideas page of that city).
    2. Otherwise the closest destination, if it is less than NEAR_KM away.
    None = unknown (no coordinates) or far from every city: no city check."""
    if str(position).isdecimal():
        chosen = next((s for s in stops if s.position == int(position)), None)
        if chosen:
            return chosen
    if lat is None or lon is None:
        return None
    near = [(distance_km(lat, lon, s.lat, s.lon), s) for s in stops if s.lat is not None]
    near = [(km, s) for km, s in near if km <= NEAR_KM]
    return min(near, key=lambda pair: pair[0])[1] if near else None


def destination_day_error(place_name, visit_date, stop):
    """Error text if the chosen day is not one of the days spent in the
    place's city (e.g. a museum in Florence on a day you are in Rome)."""
    if stop is None or visit_date is None or stop.start_date <= visit_date <= stop.end_date:
        return None
    if stop.start_date == stop.end_date:
        when = f"only on {stop.start_date:%a %d %b}"
    else:
        when = f"from {stop.start_date:%a %d %b} to {stop.end_date:%a %d %b}"
    return (f"“{place_name}” is in {stop.city}, and you are in {stop.city} {when}. "
            f"Choose one of those days, or “No day yet”.")


# ---------- reviews (1-5 stars, comment, visit date, display name) ----------
COMMENT_MAX = 1000
DISPLAY_NAME_MAX = 40


def validate_review(form):
    """Review form. Photos are checked separately (photos.py)."""
    errors = {}
    rating_text = form.get("rating", "").strip()
    comment = form.get("comment", "").strip()
    visited_text = form.get("visited_on", "").strip()
    name = " ".join(form.get("display_name", "").split())

    rating = None
    if rating_text not in {"1", "2", "3", "4", "5"}:
        errors["rating"] = "Choose a rating from 1 to 5 stars."
    else:
        rating = int(rating_text)

    if len(comment) > COMMENT_MAX:
        errors["comment"] = f"Your review must be at most {COMMENT_MAX} characters."

    visited_on = None
    if visited_text:
        visited_on = parse_date(visited_text)
        if visited_on is None:
            errors["visited_on"] = "Invalid visit date."
        elif visited_on > date.today():
            errors["visited_on"] = "The visit date cannot be in the future."

    if name and (len(name) > DISPLAY_NAME_MAX
                 or not all(ch.isalnum() or ch in " -'." for ch in name)):
        errors["display_name"] = (f"Name: at most {DISPLAY_NAME_MAX} letters, numbers, "
                                  "spaces and - ' .")

    return errors, {"rating": rating, "comment": comment or None,
                    "visited_on": visited_on, "display_name": name or None}


def city_key(city, country):
    """The key of a city review: "rome|IT" (same city name in two countries
    stays two different cities)."""
    return f"{city.strip().lower()}|{(country or '').strip().upper()}"
