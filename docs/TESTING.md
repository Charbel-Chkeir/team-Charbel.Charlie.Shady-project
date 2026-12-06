# WanderWise – Testing

## 1. Automated tests (136)

Run from the project folder, with the virtual environment active:

```
python3 -m unittest -v
```

No internet and no API key are needed: the external APIs are replaced by
fake answers (`unittest.mock`), and the tests use a temporary in-memory
database (never `app.db` and never Render's database).

| File | Tests | What it checks |
|---|---|---|
| `tests/test_api_client.py` | 20 | OpenTripMap / Open-Meteo client: data cleaning, sorting, pagination, cache, Wikimedia image sizes, and **9 failure cases** (timeout, unreachable, 401/403/404/429/500, bad JSON, missing key) |
| `tests/test_validators.py` | 11 | Server-side validation: city, category, page, coordinates, place id, sign-up, trip and itinerary rules |
| `tests/test_routes.py` | 15 | Search, place, weather and error pages; bad input never reaches the API; API down → 503; weather down → places still shown; XSS in API data is escaped |
| `tests/test_trips.py` | 14 | Trips and itinerary CRUD, validation, ownership (**403 for another user on all 8 actions**), cascade delete, CSRF on POST |
| `tests/test_ui.py` | 5 | Map data, static files, **no inline JavaScript** in templates (needed for the CSP) |
| `tests/test_multi_destination.py` | 12 | Trips with several destinations: each city with its own dates, order kept, overlapping or reversed dates refused per row, at most 10 cities, map route, weather per city, **old one-city trips upgraded without losing data** |
| `tests/test_timing.py` | 4 | Visit times: saved and shown in time order, invalid time refused, a time needs a day, the database upgrade adds the new column |
| `tests/test_ideas.py` | 6 | Suggested activities for each destination: only the trip owner, days limited to that city's dates, adding an idea to the plan, "already in your plan" |
| `tests/test_reviews.py` | 11 | Reviews and photos: one review per person (editing, not duplicating), 1–5 stars, average, **GPS data removed from photos**, fake images / too many / too big (413) refused, comments escaped, only the author can edit photos or delete, email never shown, city reviews |
| `tests/test_navigation.py` | 24 | Trip tabs and "Switch trip" (only my trips), breadcrumb only for my own trip, clear buttons; a day outside the place's city or the trip is **refused with the message inside the form** and nothing is added; success goes to the trip page; city suggestions (biggest first, no rivers or duplicates, nothing sent to the API for bad text, service down → empty list); the country of a suggestion is used; **find a place inside the city** (accents and case ignored, never looked up as a city); date picker files unchanged; **two places at the same time refused** (adding or editing; an old clash does not block saving notes); time menu with the used times; messages that hide themselves |
| `tests/test_security.py` | 14 | Security headers + CSP, rate limits (login, sign-up, search), open redirect, account enumeration, logging without passwords, cookie flags, debug off, no secrets in code, Render mode (ProxyFix, HSTS, Secure cookie, refuses to start without `SECRET_KEY`) |

The tests also ran against **PostgreSQL 16** (the database Render uses) with
the same result, and an upgrade from the Step 8 database was simulated:
old users, trips, places and favorites are kept, the new tables and columns
are added at start-up, and a second start changes nothing.

## 2. Dependency audit

```
pip install pip-audit
pip-audit -r requirements.txt
```
Result on 6 Dec 2026 (also after the navigation changes): **No known vulnerabilities found**.

## 3. Manual checklist (browser)

| # | Action | Expected |
|---|---|---|
| 1 | Search `Beirut` | Weather row, 8 categories, 12 cards, numbered map, page numbers |
| 2 | Click *Historic sites*, then page 2 | Filter highlighted, "page 2 of …" |
| 3 | Search `Qwertyzzz` | "We could not find a city called …" |
| 4 | Search `<script>` | "City name can only contain letters …" (shown as text) |
| 5 | Open a place without a photo | "Image unavailable" box |
| 6 | Sign up with `abc` / short password | Error messages, email kept, password not |
| 7 | Log in with a wrong password 6 times | 6th attempt → "Too many requests" (429) |
| 8 | Create a trip, add 3 places, use ↑ ↓ ✕ and *Edit day & notes* | Order, days and notes update; numbers match the map |
| 9 | Delete a trip → *Cancel* | Nothing deleted |
| 10 | Second account (private window) opens `/trips/1` | **403 Not allowed** |
| 11 | Narrow window (phone size) | ☰ Menu, no sideways scrolling, weather row scrolls by itself |
| 12 | New trip: Rome 7–9, *+ Add destination*, Florence (arrival prefilled 9), Venice | Trip page: route A → B → C, weather per city, 3 lettered pins joined by a dashed line |
| 13 | Edit the trip: Florence arrival before Rome's departure | Only the Florence row turns red, with "Arrive on or after …" |
| 14 | *💡 Ideas* on a destination → add one with a day and a time | Added to that day, sorted by time; the idea shows "✓ In your plan" |
| 15 | On a place: 4 stars, a comment, a phone photo → *Post review* | Review shown first with "Your review"; average updated; the photo opens full size |
| 16 | Download that photo and check its properties | No location (GPS) data |
| 17 | Second account opens the same place | Sees the review and photo with the chosen name, never the email; no *Delete* button |
| 18 | Upload a 30 MB file or a renamed `.txt` as a photo | "Upload too large" (413) / "not a supported image" — nothing saved |
| 19 | Type `flo` in the home search, press ↓ then Enter | List "Florence — Tuscany, Italy / Alabama, United States"; Enter fills Florence; the URL has `country=IT` |
| 20 | On Florence's results, type `museum` in **Find a place in Florence** | Only Florence's museums; "Change city" is a separate box |
| 21 | Trip page: tabs A, B, C · **Switch trip** · **🔎 Find a place in …** | The tab of each destination opens its page; the cursor is in the find box |
| 22 | **＋ Add to my plan** on a suggestion | Back on the trip page, scrolled to the new place, with "Added … Day 3 · … at 10:30" |
| 23 | New trip: click *Arrival*, click a day | The calendar closes at once and shows e.g. "Sun 20 Dec 2026"; in *Departure* the days before are greyed |
| 24 | Phone | Tabs scroll sideways (current tab visible); the phone's own date wheel is used |
| 25 | Place with a time 12:30 on Day 1; add another place on Day 1 | In the time menu, 12:30 is greyed out with the first place's name |
| 26 | Add a place, then wait | The "Added …" message floats under the header and disappears after about 5 s (✕ closes it at once) |

## 4. Manual checks with curl (or Thunder Client)

Replace `URL` with `http://127.0.0.1:5000` or your Render URL.

```
# Security headers (CSP, nosniff, frame options; HSTS on Render)
curl -sI URL/ | grep -i -E "content-security|x-frame|x-content|strict-transport"

# Validation: bad input -> 400, invalid place id -> 404 (rejected before calling the API),
# bad coordinates -> 400
curl -s -o /dev/null -w "%{http_code}\n" "URL/search?city=%3Cscript%3E"
curl -s -o /dev/null -w "%{http_code}\n" "URL/place/bad-id"
curl -s -o /dev/null -w "%{http_code}\n" "URL/weather?lat=999&lon=0"

# Private pages need login -> 302 redirect to /login
curl -s -o /dev/null -w "%{http_code} %{redirect_url}\n" URL/trips

# Changing data needs POST + CSRF token: GET is refused (405), POST without token is rejected
curl -s -o /dev/null -w "%{http_code}\n" URL/logout
curl -s -o /dev/null -w "%{http_code}\n" -X POST URL/trips/1/delete

# Brute force: the 6th login POST in a minute -> 429
for i in 1 2 3 4 5 6; do curl -s -o /dev/null -w "%{http_code} " -X POST -d "email=a@b.com&password=x" URL/login; done; echo
```

Expected: `400`, `404`, `400`, `302 …/login?next=/trips`, `405`, `302`, and
for the last loop the CSRF check answers first (`302` each time). To see the
`429`, use the browser (check 7 above), which sends a valid CSRF token.
