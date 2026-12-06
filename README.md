# 🧭 WanderWise — travel guide & trip planner

**GIN446 Web Programming — team project (Group 1)** · Shady Daher · Charbel Chkeir · Charlie Nadher

WanderWise lets you search any city, discover its attractions by category,
check the 7-day weather and plan a trip from A to Z: several destinations with
their own dates, suggested activities in each city, a timed day-by-day plan on
a map, and reviews with star ratings and photos shared with other travellers.
Attractions and weather come from free external APIs; the team database stores
only user accounts and what users create (favorites, trips, reviews, photos).

**Live site:** https://YOUR-APP.onrender.com  &nbsp;·&nbsp;  **Repository:** https://github.com/Charbel-Chkeir/team-Charbel.Charlie.Shady-project

---

## Features

| For | Feature |
|---|---|
| Everyone | Search a city with **suggestions while typing** ("Florence, Tuscany, Italy" or "Florence, Alabama") · **find a place by name inside the city** (the search never jumps to another city) · filter attractions by **8 categories** · **pagination** · numbered **map** of the results · attraction page with photo, description, address, Wikipedia/website links and a map · **7-day weather** for any place |
| Logged-in users | **Favorites** (save / remove) · **Trips with several destinations** (up to 10 cities, each with its own arrival and departure dates) · **Trip navigation**: one tab per destination, "Switch trip" menu, breadcrumb on places opened from a trip · **Suggested activities** and **🔎 Find a place in <city>** for each destination, added to the plan in one click (then back to the trip page) · days offered = the days spent in that place's city; a wrong day is refused with the message **inside the form** · **date picker** that closes on the first click · times chosen from a menu (every 15 min) where the times **already used that day are greyed out**: two places cannot be at the same time · short messages ("Added …") that **disappear by themselves** · **Itinerary**: a day and a **time** for each place, notes, reorder (↑ ↓), edit, remove · trip page with the **route A → B → C**, the **weather of each city** and a map · **upcoming / past trips** kept |
| Travellers sharing | **Reviews** of places and cities: **1 to 5 stars**, a comment, the visit date, up to **4 photos** (location data removed), the name to show · average rating on place, search and city pages · one review per person, editable and deletable by its author |
| Accounts | Sign up, log in, log out (sessions, hashed passwords) — written by the team |

Designed for phones and desktop (responsive layout, mobile menu), with loading
states ("Searching…"), empty states and friendly error pages.

## Tech stack

- **Backend:** Python, Flask, Flask-SQLAlchemy, Flask-WTF (CSRF), Flask-Limiter (rate limits), gunicorn
- **Database:** PostgreSQL on Render (SQLite locally)
- **Frontend:** Jinja templates, CSS (no framework), small vanilla JavaScript, Leaflet maps and flatpickr date picker (both self-hosted)
- **External APIs:** [OpenTripMap](https://dev.opentripmap.org) (cities, attractions, details) · [Open-Meteo](https://open-meteo.com) (weather and city suggestions, no key) · map tiles © OpenStreetMap

## Architecture

```mermaid
flowchart LR
    B[Browser] -- HTTP --> R[app.py<br/>routes]
    R --> V[validators.py<br/>server-side validation]
    R --> A[api_client.py<br/>timeouts · cache · errors]
    R --> M[models.py<br/>SQLAlchemy]
    A --> OTM[(OpenTripMap API)]
    A --> OM[(Open-Meteo API)]
    M --> DB[(PostgreSQL on Render)]
    R --> T[templates/ + static/<br/>Jinja, CSS, JS, Leaflet]
```

Each file has one job: routes in `app.py`, every external call in
`api_client.py` (the rest of the app never sees raw API JSON), all input checks
in `validators.py`, the tables in `models.py`.

## Database

```mermaid
erDiagram
    USER ||--o{ FAVORITE : saves
    USER ||--o{ TRIP : plans
    USER ||--o{ REVIEW : writes
    TRIP ||--o{ TRIP_STOP : "goes to"
    TRIP ||--o{ TRIP_ITEM : contains
    REVIEW ||--o{ REVIEW_PHOTO : has
    USER { int id PK
           string email UK
           string password_hash
           string display_name }
    FAVORITE { int id PK
               int user_id FK
               string place_xid
               string place_name
               string place_image
               datetime created_at }
    TRIP { int id PK
           int user_id FK
           string title
           string destination
           float dest_lat
           float dest_lon
           date start_date
           date end_date
           datetime created_at }
    TRIP_ITEM { int id PK
                int trip_id FK
                string place_xid
                string place_name
                float place_lat
                float place_lon
                date visit_date
                time visit_time
                string notes
                int sort_order }
    TRIP_STOP { int id PK
                int trip_id FK
                int position
                string city
                string country
                float lat
                float lon
                date start_date
                date end_date }
    REVIEW { int id PK
             int user_id FK
             string target
             string target_key
             string target_name
             int rating
             string comment
             date visited_on
             datetime created_at
             datetime updated_at }
    REVIEW_PHOTO { int id PK
                   int review_id FK
                   blob data
                   blob thumb
                   int width
                   int height }
```

`TRIP` keeps a summary of its stops (label "Rome → Florence → Venice", first
city's coordinates, overall dates) so the trip list needs no extra query.
A review's `target` is `place` (key = OpenTripMap `xid`) or `city`
(key = `rome|IT`). Photos are stored in the database because Render's disk is
emptied at every deploy.

Rules enforced by the database itself: unique email; a user saves a place only
once (`user_id, place_xid`); a place appears once per trip (`trip_id, place_xid`);
`end_date >= start_date` (trips and stops); one stop per position in a trip;
one review per user per place or city; rating between 1 and 5. Deleting a
user, a trip or a review deletes what belongs to it (cascade). Places are identified by OpenTripMap's id (`xid`); their name and
coordinates are kept so lists and maps need no extra API calls.

## Routes

| Method | Route | Login | Purpose |
|---|---|---|---|
| GET | `/` | | Home: search form |
| GET | `/search?city=&country=&kind=&page=&q=` | | Attractions of a city (category, page, name filter `q`), weather, map; `country` comes from a suggestion |
| GET | `/place/<xid>` | | Attraction details, map, save / add to trip |
| GET | `/weather?lat=&lon=&name=` | | 7-day forecast |
| GET | `/api/cities?q=` | | City suggestions while typing (JSON, at least 3 letters) |
| GET, POST | `/signup`, `/login` | | Create an account / log in |
| POST | `/logout` | ✓ | Log out (clears the session) |
| GET | `/favorites` | ✓ | My favorites |
| POST | `/favorites/add`, `/favorites/remove` | ✓ | Save / remove a favorite |
| GET | `/trips` | ✓ | My trips (upcoming, past) |
| GET, POST | `/trips/new`, `/trips/<id>/edit` | ✓ owner | Create / edit a trip |
| GET | `/trips/<id>` | ✓ owner | Trip page: itinerary, weather, map |
| POST | `/trips/<id>/delete` | ✓ owner | Delete a trip and its places |
| POST | `/trips/items/add` | ✓ owner | Add a place to one of my trips |
| POST | `/trips/<id>/items/<item>/update` · `/move` · `/delete` | ✓ owner | Edit day, time & notes · reorder · remove |
| GET | `/trips/<id>/stops/<n>/ideas?kind=&page=` | ✓ owner | Suggested activities for destination *n* |
| POST | `/place/<xid>/review` | ✓ | Write or update my review of a place (multipart, photos) |
| GET, POST | `/reviews/city?city=` | read: everyone · write: ✓ | Reviews of a city / write mine |
| POST | `/reviews/<id>/delete` | ✓ author | Delete my review and its photos |
| GET | `/photos/<id>`, `/photos/<id>/thumb` | | A review photo (full size / thumbnail), `image/jpeg` |

Every POST needs a CSRF token. "owner" = another user's trip returns **403**.

## Run it locally

1. Open the folder in VS Code and create a virtual environment:
   - macOS/Linux: `python3 -m venv venv` then `source venv/bin/activate`
   - Windows: `python -m venv venv` then `venv\Scripts\activate`
2. `pip install -r requirements.txt`
3. Get a free OpenTripMap key at https://dev.opentripmap.org/register and set it **in the terminal** (never in a file):
   - macOS/Linux: `export OPENTRIPMAP_API_KEY="your-key"`
   - Windows: `$env:OPENTRIPMAP_API_KEY="your-key"`
4. `python reset_db.py` (type `yes`) to create the local tables
5. `flask run --debug` and open http://127.0.0.1:5000

`python check_api.py` checks that the key and both APIs answer.

## Environment variables

| Name | Where | Purpose |
|---|---|---|
| `OPENTRIPMAP_API_KEY` | local + Render | OpenTripMap key |
| `SECRET_KEY` | Render (required) | Signs session cookies and CSRF tokens. Generate: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DATABASE_URL` | Render | PostgreSQL connection (set by linking `team-db`); without it, local SQLite `app.db` is used |
| `FLASK_DEBUG` | local only | `1` = debug mode (never on Render) |

`RENDER` is set by Render itself; the app uses it to enable HTTPS-only cookies,
HSTS and the proxy fix, and to refuse to start without `SECRET_KEY`.

## Deployment (Render)

- Web service built from this repository (`main` branch), start command in `Procfile`: `gunicorn app:app`.
- PostgreSQL database `team-db`; tables are created automatically on start (`db.create_all()`).
- **Upgrades keep the data**: at start-up `migrations.py` adds the new columns
  (`trip_item.visit_time`, `user.display_name`) and gives every old one-city
  trip its stop. Both steps do nothing when already done, so every deploy is safe.
- Only for a change `migrations.py` does not handle (renaming or removing a column),
  reset the database from a laptop: `DATABASE_URL="<External Database URL>" python3 reset_db.py` (deletes all data).

## Testing

**136 automated tests** (`python3 -m unittest -v`) — no internet or API key needed,
also run against PostgreSQL. Plus a manual browser checklist and curl checks.
Details: [docs/TESTING.md](docs/TESTING.md).

## Security

OWASP Top 10 (Week 11) covered item by item — access control (403 on other
users' data), CSRF, rate limits, CSP and security headers, hashed passwords,
validation, safe error handling, logging, pinned and audited dependencies.
Details: [docs/SECURITY.md](docs/SECURITY.md).

## Project structure

```
app.py              routes, auth, trips, security settings
api_client.py       OpenTripMap + Open-Meteo (timeouts, cache, errors)
validators.py       server-side validation of every form and query
models.py           User, Favorite, Trip, TripStop, TripItem, Review, ReviewPhoto
migrations.py       safe upgrades at start-up (new columns, stops for old trips)
photos.py           checks and cleans uploaded photos (Pillow, metadata removed)
reset_db.py         drop and recreate the tables
check_api.py        quick live check of the key and both APIs
templates/          Jinja pages (_macros.html = shared pieces)
static/             style.css, js/app.js, js/map.js, js/dates.js, vendor/leaflet/, vendor/flatpickr/
                    style-pretty.css = optional theme, NOT linked yet (see below)
tests/              136 unittest tests
docs/               SECURITY.md, TESTING.md, AI_STATEMENT.md
requirements.txt    pinned dependencies · Procfile  start command for Render
```

## Team

| Member | Main responsibilities |
|---|---|
| **Charbel Chkeir** | Database models, authentication & sessions, favorites, trips & itinerary routes, validation, deployment |
| **Shady Daher** | `api_client.py` (OpenTripMap, Open-Meteo), search / attraction / weather routes |
| **Charlie Nadher** | Templates, CSS, responsive layout, Leaflet maps, loading / empty / error states |

Work was done on feature branches merged through pull requests
(`feature/auth`, `feature/models`, `feature/api-client`, `feature/search-routes`,
`feature/trips`, `feature/ui`, `feature/hardening`, `feature/docs`,
`feature/multi-destination`, `feature/timing`, `feature/ideas`, `feature/reviews`,
`feature/pretty-theme`, `feature/navigation`).

## Optional theme (`static/style-pretty.css`)

A warmer look (sand background, sea-blue buttons, coral highlights, serif
headings, softer cards, a timeline for the days) as a layer on top of
`style.css`. It only changes colours, fonts and shadows, not the layout. To try
it, add this line in `templates/base.html` right after the `style.css` line;
delete it to go back:

```html
<link rel="stylesheet" href="{{ url_for('static', filename='style-pretty.css') }}">
```

## AI use (Level 2 — assisted)

AI (Claude, by Anthropic) was used as an assistant throughout the project.
What it did, what we decided, and how every part was verified and tested:
[docs/AI_STATEMENT.md](docs/AI_STATEMENT.md).

## Credits

Places data © [OpenTripMap](https://opentripmap.io) and [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL), descriptions from Wikipedia ·
Weather and city suggestions: [Open-Meteo](https://open-meteo.com) (CC BY 4.0), city data based on [GeoNames](https://www.geonames.org) · Maps: [Leaflet](https://leafletjs.com) (BSD-2-Clause), tiles © OpenStreetMap · Date picker: [flatpickr](https://flatpickr.js.org) (MIT).
