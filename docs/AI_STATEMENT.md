# AI Contribution Statement — WanderWise (GIN446, Group 1)

Course policy: **Level 2 — Assisted** (disclose, verify and test every
contribution). This file states which AI tool we used, what it produced, what
we decided ourselves, and how each part was checked. The full conversation is
submitted with the project (see the end of this file).

## Tool

- **Claude** (Anthropic), model *Claude Opus 5.5*, in the Claude app.
- One continuous conversation, started 22 November 2026, used for steps 1–9 below.
- Role: a senior teammate who reviewed our material, asked clarifying
  questions, wrote code in small commented steps, explained it, tested it,
  and helped write the documentation.

> **To complete:** state here whether AI was used for the proposal
> (Week 9–10). If not, write "The proposal was written without AI."

## How we worked with it

1. **Context first.** We gave Claude all course lectures and labs, our own lab
   repository, the Week 9 setup steps, the project guidelines and rubric, our
   proposal and the team repository, and asked it to *review everything and
   ask us questions before writing anything*. It asked 8 questions (scope,
   repository state, API key, deadline, professor feedback, CSRF, working style,
   file delivery); we answered them.
2. **Working style we chose:** "Option B" — Claude writes each step as small,
   commented code with an explanation of every part, we read it, run it, test
   it and commit it ourselves. Each step was delivered as a zip of changed
   files, applied on a feature branch, tested locally, pushed and merged
   through a pull request.
3. **One step at a time** (we said: "help me with all parts, but step by step").

## What the AI produced, what we decided, how it was verified

| Step (branch) | Produced with AI | Our decisions / changes | Verification ("AI" = run by Claude before delivery, "Us" = run by us) |
|---|---|---|---|
| 1 Auth & security (`feature/auth`) | Sign-up, log-in, log-out, sessions, validators, CSRF (Flask-WTF), cookie settings, `.gitignore`, `check_api.py` | We asked for CSRF protection and POST logout (our proposal; Week 9). | AI: 14 scripted checks · Us: sign-up, log-in, log-out, favorites tested locally |
| 2 Database (`feature/models`) | `models.py` (Favorite adapted, Trip, TripItem, constraints, cascades), `reset_db.py` | Tables and fields come from our proposal. AI proposed extra columns (`created_at`, coordinates) to avoid a second Render reset — reviewed and accepted. | AI: tests on SQLite **and PostgreSQL 16** · Us: local reset and favorites; *to complete: Render reset* |
| 3 API client (`feature/api-client`) | `api_client.py` (OpenTripMap, Open-Meteo, timeouts, cache, errors), 19→20 unit tests | APIs chosen in our proposal. AI found that OpenTripMap has no `offset` parameter and proposed caching one list and paging it ourselves — accepted. | Us: `check_api.py` and `python3 api_client.py Beirut` with **our real key** (148 places, details, 7-day forecast, cache); 19 tests OK |
| 3b–3d Images | Wikimedia thumbnail fix, "Image unavailable" placeholder, card alignment | **We found** the broken photos (screenshots), **found** that some photos still failed after the first fix, **asked** for an "Image unavailable" placeholder instead of hiding the photo, and **asked** to align the Remove buttons. | Us: checked in the browser after each fix; 20 tests OK |
| 4 Search routes (`feature/search-routes`) | `/search`, `/place/<xid>`, `/weather`, validators, error pages, templates, 26 tests | **We asked** to move the footer to the bottom of short pages. | Us: 46 tests OK; manual checks (search, unknown city, footer) |
| 5 Trips (`feature/trips`) | Trip & itinerary routes with ownership checks (403), validation, templates, 14 tests | Feature from our proposal (trip planner). Rules such as "max 60 days" and "places on removed days become unscheduled" were AI proposals we accepted. | AI: 60 tests on SQLite and PostgreSQL · Us: *to complete* (e.g. second account gets 403) |
| 6 UI & maps (`feature/ui`) | New CSS, Leaflet maps (self-hosted), `app.js`, `map.js`, mobile menu, loading states, 5 tests | Leaflet map is in our proposal. Self-hosting it (for a CSP) was an AI proposal we accepted. | AI: 65 tests + browser checks (desktop, phone) · Us: *to complete* |
| 7 Hardening (`feature/hardening`) | Rate limits, CSP and security headers, ProxyFix, logging, pinned versions, 14 security tests, `docs/SECURITY.md`, `docs/TESTING.md` | Follows the Week 11 checklist. | AI: 79 tests, `pip-audit` (no known vulnerabilities) · Us: *to complete* (6 wrong logins → 429; headers on Render) |
| 8 Docs (`feature/docs`) | README, this statement (draft) | We completed and corrected the blanks marked "To complete". | Us: *to complete* |
| 9a Several destinations (`feature/multi-destination`) | `TripStop` table, trip form with one row per city (add / remove in `app.js`), date rules between cities, route and weather per city, `migrations.py`, 12 tests | **Our request:** "let the user choose many destinations when planning a trip". **We chose** own dates for each city (from 3 options) and to **keep the existing Render data** (an upgrade at start-up, not a reset). | AI: 101 tests on SQLite and PostgreSQL, upgrade of a Step 8 database simulated, browser checks (desktop, phone) · Us: *to complete* |
| 9b Times (`feature/timing`) | Visit time for each place, plan sorted by time, 4 tests | **Our request:** plan a trip "from A to Z" with timing. | AI: tests on both databases · Us: *to complete* |
| 9c Suggested activities (`feature/ideas`) | "💡 Ideas" page per destination (attractions by category, add with a day and a time), 6 tests | **Our request:** "suggested activities on what the user will do in a certain destination". Reusing OpenTripMap attractions as the suggestions was an AI proposal we accepted. | AI: tests · Us: *to complete* |
| 9d Reviews & photos (`feature/reviews`) | `Review`, `ReviewPhoto`, `photos.py` (Pillow), review forms, star picker (CSS only), city reviews, 11 tests | **Our request:** feedback on visited places and cities, a 5-star rating, photos shared with other users. Storing photos in the database (Render's disk is wiped), removing GPS data, one review per person and showing a chosen name instead of the email were AI proposals we accepted. | AI: 112 tests on SQLite and PostgreSQL, upgrade simulated, `pip-audit`, browser checks (star picker, upload, phone) · Us: *to complete* |
| 10 Navigation & search (`feature/navigation`) | Trip tabs, "Switch trip", breadcrumb (`_trip_nav.html`); labelled buttons; day must be in the place's city, error shown inside the form, then back to the trip page; city suggestions (`/api/cities`, Open-Meteo geocoding, ARIA combobox in `app.js`); "Find a place in <city>"; flatpickr date picker (`dates.js`, self-hosted); 20 tests | **Our six requests:** a clear menu between trips, destinations and places; clearer Ideas / Search buttons; an error when a place's day is outside the trip, and going back to the trip after adding; suggestions while typing a city; the search inside a city must stay in that city; a date picker that does not need a click outside. Using Open-Meteo for suggestions (no key) and flatpickr were AI proposals we accepted. | AI: 132 tests on SQLite and PostgreSQL, `pip-audit`, browser checks (keyboard, mouse, phone, CSP) · Us: *to complete* |
| 11 Plan polish (`feature/plan-polish`) | Letter next to the city name; "Suggested activities" button removed; no two places at the same time (server check + greyed-out times in a 15-minute time menu, `time_select` macro); messages that hide themselves after 5 s; 4 tests | **Our five requests** from screenshots of our own test trip (two places at 12:30). Showing the time menu with taken times and turning the message into a floating notice were AI proposals we accepted. | AI: 136 tests on SQLite and PostgreSQL, browser checks · Us: *to complete* |
| 9e Optional theme (`feature/pretty-theme`) | `static/style-pretty.css` (not linked) | **Our request:** a separate CSS file to make the site prettier, kept apart so the team decides later. | AI: before/after screenshots of 8 pages, desktop and phone, contrast ratios checked · Us: *to complete* (team decision: keep it or not) |

## Mistakes the AI made (and how they were caught)

Disclosed because checking the AI was part of our job:

- It said our local `app.db` would stay after removing it from Git; `git pull`
  deleted it (no harm: recreated empty). Claude corrected the explanation.
- It gave shell commands with `#` comments that zsh (macOS) does not accept;
  our terminal output showed the errors and the commands were re-sent without comments.
- It suggested "Atlantis" as an unknown city; the app found Atlantis, South
  Africa — the app was right, the test case was wrong.
- Its first image fix used a fixed 500 px width; we found photos that still
  failed (originals smaller than 500 px) → changed to rounding down.
- Problems found by the automated / browser tests before we received the code:
  SQLite and PostgreSQL sort empty dates differently; page wider than the
  phone screen; reading a deleted row after `commit()`; map shifted on phones;
  rate limiter would have counted all Render visitors as one IP (fixed with ProxyFix).
- Found by tests and browser checks during step 9, before delivery: destination
  pins hidden under place pins on the map; a date error highlighted the wrong
  box; the review form was **hidden from logged-in users** (Jinja macros
  imported without `with context` do not see `current_user`); the "upload too
  large" (413) page crashed because it ran before the user was loaded; the
  PostgreSQL upgrade needed quotes around the table name `user` (a reserved
  word); one badge colour in the optional theme had too little contrast; one
  test contained an assertion that could never fail (rewritten).
- Found during step 10, before delivery: the suggestion box made the City
  field 240 px tall in the trip form (a flex size meant for a row applied to a
  column); the cursor was not placed in the "Find" box because browsers ignore
  `autofocus` on pages opened at an `#anchor` (fixed in `app.js`); long day
  names overflowed the idea cards; on phones the current destination tab was
  scrolled out of view.

## Each member's verification

Each member read, ran and can explain the files listed (Level 0 oral defense).

| Member | Files I can explain line by line | How I checked them |
|---|---|---|
| Charbel Chkeir | `app.py` (auth, favorites, trips, security), `models.py`, `validators.py`, `reset_db.py`, `tests/test_trips.py`, `tests/test_security.py` | *To complete* |
| Shady Daher | `api_client.py`, search / place / weather routes in `app.py`, `check_api.py`, `tests/test_api_client.py`, `tests/test_routes.py` | *To complete* |
| Charlie Nadher | `templates/`, `static/style.css`, `static/js/app.js`, `static/js/map.js`, `tests/test_ui.py` | *To complete* |

> **To complete:** decide who explains the step 9 files — `migrations.py`,
> `photos.py`, the trip-stop / review / photo routes in `app.py`,
> `templates/ideas.html`, `templates/_reviews.html`, `templates/city_reviews.html`,
> `static/style-pretty.css`, the step 10 files (`templates/_trip_nav.html`,
> `static/js/dates.js`, `static/vendor/flatpickr/`, `tests/test_navigation.py`)
> and the new test files — and add them above.

## Interaction history

Submitted with the project as *(choose one and delete the other)*:
- **Share link:** `https://claude.ai/share/…` — created with the **Share** button
  of the chat. Attached files (lectures, zips) are not included in a shared
  link, only the conversation.
- **Export:** Settings → Privacy → *Export data* (web or desktop app; the download
  link arrives by email).
