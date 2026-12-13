# CORS Rural Water Mapper (PWA prototype v0.3, with login)

Scale-ready architecture, with a prototype implementation. Not yet production-scale tested.

Project "Rural Infrastructure Mapping"
PostGIS + FastAPI + Leaflet, with a QA engine that auto-flags weak records.
**The sample data is synthetic (a fictional village near Tirupati). Nothing here claims CORS-validated accuracy.**

## What's inside
- `db/migrations/001_init.sql` - PostGIS schema: `assets`, `network_edges` (your data model, plus `pipeline_asset` on edges)
- `backend/app/qa.py` - the 5 QA rules as pure Python (thresholds at the top: 3 years, 10 m, 1 m duplicate radius)
- `backend/app/ingest.py` - CSV and GeoJSON parsing/validation
- `backend/app/store.py` - PostGIS store, plus an in-memory store for tests/no-DB demos
- `backend/app/main.py` - FastAPI app; serves the map at `/`
- `frontend/index.html` - Leaflet map, red = flagged, green = clean, click for details
- `frontend/field.html` + `frontend/static/` - mobile field recorder with IndexedDB outbox
- `frontend/manifest.webmanifest`, `frontend/sw.js` - install manifest + offline field shell
- `db/migrations/002_notes.sql` - persists field notes on existing databases; `004`-`006` are the tank-polygon, repeated-reading and survey-method upgrades
- `data/village_water_assets_sample.csv` - 14 assets + 7 edges, 4 planted flaws; `scripts/make_sample.py` regenerates it
- `tests/test_qa.py` - checks the QA engine and API flag the planted flaws

## Run locally (Docker)
```
docker compose up --build          # PostGIS on :5432 (schema auto-applied), API on :8000
python scripts/load_sample.py      # asks for the admin login (local default: admin / local-dev-password-1)
open http://localhost:8000         # map; /field for recorder; /docs for the API
```
No Docker? Run the API with the in-memory store (data resets on restart):
```
pip install -r backend/requirements.txt
AUTH_SECRET=any-random-string-of-32-or-more-characters ADMIN_USERNAME=admin ADMIN_PASSWORD=local-dev-password-1 COOKIE_SECURE=0 STORE=memory uvicorn backend.app.main:app --reload
python scripts/load_sample.py
```
(On Windows PowerShell set each variable first, e.g. `$env:AUTH_SECRET="..."`, then run `uvicorn`.
```
```
Tests: `pip install pytest httpx && python -m pytest tests`

## Login and access (v0.3)
Every data endpoint now needs a login. Public: `/health` and the app shells (`/`, `/field`, JS/CSS, manifest), which contain no data. The API docs page `/docs` is public too, but it only shows endpoint names.

**Design choice.** Accounts live in a `users` table (scrypt-hashed passwords, a role per user). A login sets a signed token (JWT, HS256) in an HttpOnly, SameSite=Strict cookie; scripts can send the same token as `Authorization: Bearer`. Why this over a hosted login service: nothing extra to sign up for, works on Render free + Neon with no new service, and the users table + roles + stateless signed token are the same pieces a bigger system uses. When you grow, swap the token check for an identity provider (Auth0, Supabase Auth, Keycloak) without touching the endpoints, because they only ask for "viewer / collector / admin".

| Role | Can do |
|---|---|
| viewer | read map, assets, summary, QA report |
| collector | viewer + add field records (`/ingest/geojson`) |
| admin | everything + CSV upload + create/disable users |

- First admin: created automatically on the first login attempt from `ADMIN_USERNAME` + `ADMIN_PASSWORD` when the users table is empty. After that those two variables are not needed (remove `ADMIN_PASSWORD` from Render once you can log in).
- Create more users (admin): in `/docs` click Authorize, log in, then `POST /auth/users` with `{"username":"ravi","password":"at-least-12-characters","role":"collector"}`. Disable with `POST /auth/users/{name}/disable`; a disabled user is locked out immediately. Change your own password with `POST /auth/password`.
- `AUTH_SECRET` (32+ random characters) is required; the app refuses to start without it. Changing it logs everyone out.
- Sessions last 7 days (`AUTH_TOKEN_HOURS`, default 168). `COOKIE_SECURE=0` is for plain-http local use only; leave it unset on Render (HTTPS).
- Brute force: 8 failed logins per username+IP per 15 minutes, then 429. Counted per server process, so move it to the database when you run more than one instance.
- Field PWA: records are saved on the phone first. If the login has expired, sync pauses, shows "Login needed", and the records are left exactly as saved (no failed-attempt count). Log in on the same screen and sync resumes. This holds across page reloads and app restarts.

### Setting the secret and admin login on Render (never paste these in chat)
1. On your own computer make a secret. PowerShell: `[Convert]::ToBase64String((1..48 | ForEach-Object { Get-Random -Maximum 256 }))` or any Python: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. Render dashboard > your web service > Environment > Add variable. Add `AUTH_SECRET` (the string above), `ADMIN_USERNAME` (e.g. `ritu`) and `ADMIN_PASSWORD` (a long passphrase, 12+ characters). Save; Render redeploys.
3. Open your Render URL, log in once, then delete `ADMIN_PASSWORD` from the Environment page.
4. Keep a copy of the secret and password in a password manager, not in the repo, chat or email.
Add the same three variables (`AUTH_SECRET`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`) to any other host. The `users` table is created automatically in Neon on first use; `db/migrations/003_users.sql` is the same SQL if you prefer to run it by hand.

## API
- `POST /ingest/csv` (file upload; `record_type` column = asset|edge; geometry as WKT)
- `POST /ingest/geojson` (FeatureCollection; optional top-level `edges` array)
- `GET /assets?asset_type=&flagged=&bbox=minLon,minLat,maxLon,maxLat&limit=&offset=` returns GeoJSON
- `GET /assets/{id}`, `GET /edges`
- `GET /qa/report` recomputes all flags and returns the report. QA also runs automatically after every ingest.

## QA rules (`quality_flag` = `ok` or comma-separated codes)
`missing_attributes`, `survey_old` (>3 yrs), `low_accuracy` (>10 m, or missing), `duplicate_point` (same type within 1 m), `dangling_edge`.
`low_accuracy` starts at 10 m because field positions come from repeated phone GPS readings, not a survey receiver; a 1 m limit flagged almost every phone capture.
Thresholds are starting values, not validated; tune them in `qa.py`.

## Free tools and hosting (checked October 3, 2026)
Local Docker + PostGIS + FastAPI + this PWA require no paid service. No service was deployed, account created or spending committed in this build.
- **Database:** Supabase is a possible hosted PostGIS route; verify its current free plan and enable the PostGIS extension before choosing it. Run every migration in `db/migrations` and set `DATABASE_URL`. This option has not been tested here.
- **API + PWA:** Serve the entire app on one HTTPS origin. Render has free web services but spins them down after 15 idle minutes; waking can take about a minute. Free web services are not for production. Use a persistent external database, never the in-memory preview store. Source: https://render.com/docs/free
- **Railway:** Current Free plan has $1/month credit, not unlimited hosting. Hobby is paid ($5/month). Do not assume continuous uptime without checking usage and limits. Source: https://docs.railway.com/reference/pricing/plans
- **Separate static hosting:** The existing map supports an API URL query parameter. The new PWA uses same-origin API calls and routes; deploy together for now. Netlify/Vercel need a proxy/rewrite for `/ingest/*`, `/assets*`, `/qa/*`, `/field`, `/sw.js` and `/manifest.webmanifest` before this PWA works there. Not configured or tested.
- **Map tiles:** OSM data is open, but its public tile server is a limited service with a usage policy. No bulk/offline tile downloading; a production/offline map needs a compliant provider or your own tiles. Source: https://operations.osmfoundation.org/policies/tiles/

## Scale path (same core architecture, further engineering required)
1. Managed PostGIS on a paid plan (Supabase Pro, AWS RDS, Google Cloud SQL, Azure); same schema, same SQL.
2. Add connection pooling (PgBouncer / Supabase pooler) and swap per-request connections in `store.py` for a pool.
3. Run the API on 2+ instances behind a load balancer; it is stateless. Move bulk ingest to a background worker queue.
4. Vector tiles (`ST_AsMVT`, or pg_tileserv/Martin) and a MapLibre GL frontend once you have lakhs of features.
5. Add auth, roles and audit trails; add a proper migration tool (Alembic/sqitch) beside `db/migrations`.
6. Confirm the organiser-provided CORS hardware/service/data access at orientation. Phone GPS is not a substitute for survey-grade positioning.

## Known limits of this first cut
- Schema SQL and the PostGIS store were written to standard PostGIS usage but not run against a live PostGIS server in the build sandbox; the in-memory path is what the tests cover. First `docker compose up` is the real check.
- The QA run re-checks the whole table each time (fine for a village, add per-area scoping later).
- Duplicate check is O(n^2) in Python; move it to a PostGIS `ST_DWithin` self-join with the GIST index for large data.
- No auth. Not for public exposure with real data yet.

## Install and use the field PWA
1. Start locally as above. Desktop localhost is a secure context; a phone opening `http://<laptop-IP>:8000` is **not**. On a real Android phone, serve the app over HTTPS (or use an HTTPS development tunnel you control). Location and service workers require a secure context.
2. Open `/field` online once. Wait for the page to load and the service worker to take control. Chrome on Android: menu > Add to home screen / Install app. An Install app button appears when the browser offers it. Actual installation prompts depend on the browser; the install action was not tested on a physical phone.
3. Select asset type, enter surveyed-by, allow location permission, and capture GPS. A point capture records about one fix per second for 60 s and stores the median position; each pipeline vertex records for 20 s, and a pipeline needs two or more vertices. The screen shows a live counter and every reading; nothing is dropped for poor accuracy. Coordinate order sent to GeoJSON is longitude, latitude.
4. Only the summary is stored per position: median position, reading count and spread. Stored accuracy is the larger of the median device accuracy and twice the spread; for a pipeline it is the worst vertex. Survey method is chosen from five values: Phone GPS (`handheld_gps`), Handheld GPS (`gnss_handheld`), GNSS receiver (`gnss_rtk`), Digitized from map (`digitized_from_map`) and Open source dataset (`open_source_dataset`). Map-tapped tank corners are always `digitized_from_map` and the method field is locked while they are recorded. Choosing `digitized_from_map` or `open_source_dataset` shows a Source note field for the platform and date, e.g. "Bhuvan 2026-11-20". `cors_rtk` and `dgps` remain valid stored values for imports and still appear in the counts, but the recorder does not offer them. Positions are labelled "phone GPS reading" and no CORS or cm-level accuracy is claimed. Actual hardware integration is deferred.
5. Fill any known attributes and notes. Empty values stay empty for QA. Save writes to IndexedDB first; successful local persistence is required before the form clears. Field IDs use `F-<UUID>` to avoid collisions with sample/import IDs.
6. When online, foreground sync runs automatically on save, page open and the online event. Use Sync now to retry (including after a sleeping hosting service wakes). Successful acknowledgement removes the item. Server errors stay visible; network errors preserve the queue. Repeated uploads use the same ID and the existing server upsert avoids duplicate rows.
7. Test offline: open online once, turn off network, reload `/field`, capture and save, reload again to see the pending row, then restore network and sync. GPS availability without network varies by device and environment.
8. Export pending GeoJSON before clearing browser storage or changing the app origin. Browser storage can be evicted or cleared; it is not a guaranteed backup. Private/incognito mode is unsuitable for fieldwork. Use one app tab while recording.

Only the field shell works offline. The Leaflet/CDN map and online basemap are not cached. There is no reliable background sync after closing the app; reopen it to upload. Unsaved form entries and unsaved GPS vertices are not preserved after a reload. A saved queue item contains the completed geometry and attributes.

### Database upgrade
Fresh Docker volumes apply every `*.sql` file in `db/migrations` in filename order. Existing volumes do not rerun initialization scripts, so apply new migrations explicitly before using a version that needs them:
```
docker compose exec -T db psql -U cors -d cors < db/migrations/005_repeated_readings.sql
docker compose exec -T db psql -U cors -d cors < db/migrations/006_survey_methods.sql
```
`005_repeated_readings.sql` adds the optional `n_readings` and `spread_m` summary columns (additive and idempotent; existing rows keep NULL).
`006_survey_methods.sql` adds the optional `source_note` column and widens the `survey_method` check to the three new values (`gnss_handheld`, `gnss_rtk`, `open_source_dataset`). Without it, a record saved with one of those values is rejected by the database. It is idempotent.
The app also applies both migrations' column and constraint changes itself on first use, like the users table, so an un-migrated database does not break the map or the recorder. Run 006 by hand anyway if you want the schema change auditable before deploying.
For Supabase, run `002_notes.sql` in the SQL editor. Notes are an additive field; original ASSETS fields are unchanged. QA flags remain server-derived.

### Tests
```
python -m pytest -q                     # API/QA/PWA/auth/repeated-reading tests (login, roles, tokens, every route needs login)
node --test tests/queue.test.cjs tests/tank-geometry.test.cjs tests/gps-perimeter.test.cjs tests/repeated-readings.test.cjs
pip install playwright
python scripts/smoke_pwa.py            # installed Chrome at /usr/bin/google-chrome
python scripts/smoke_auth.py           # login screens + offline record survives an expired login
```
The browser smoke runs an isolated localhost API with `STORE=memory` and mocked device coordinates. It tests a real service worker and IndexedDB: offline reload, saved-queue persistence, backup export, reconnection sync, notes, point/line geometry, device accuracy and denied permission. It saves mobile/offline/desktop screenshots to `/downloads/`. Change the Chrome path and screenshot destination for another OS. It does not prove real phone GNSS quality or PostGIS behaviour.

### Release and safety
Bump the shell cache version in `sw.js` whenever cached UI files change. Close all app windows to let an updated worker activate. Do not automatically delete pending IndexedDB items during upgrades. Login and roles exist (v0.3) but there is no server-side survey audit trail, no password reset by email, no rate limit shared across instances and no HTTPS enforcement in the app itself (Render supplies HTTPS). Review these before real village data goes in.

## Progress and remaining work
Completed: data model + synthetic sample, backend/map/QA skeleton, phone field form, point and pipeline capture, manifest/icons/offline shell, persistent retryable outbox, note storage migration, automated browser offline tests.
Done in v0.3: login + roles + offline-safe sync. Next before orientation: physical Android install/GPS/offline trial; live PostGIS/Docker run + notes migration check; region and asset-type filter UI + analysis panel; scoped QA/performance work and a load test; end-to-end demo rehearsal. The map currently has no filter controls, despite API filtering support.
CORS data access and government map PDF digitisation are deliberately deferred until after orientation. Orientation date currently supplied by the project owner: October 25, 2026. Keep prototype completion before that date; this repo alone is not the completed prototype.

## Repeated phone GPS readings (Dec 2026)
Phone GPS is not a survey instrument, so the field recorder now repeats each reading and discloses the result instead of claiming accuracy:

- **Point capture:** about one fix per second for 60 s, with a visible counter and the list of readings. The stored position is the median of those fixes.
- **Pipeline vertex:** the same repeated capture, 20 s per vertex. There is no single-fix ("quick vertex") option.
- **Nothing is thrown away for poor accuracy.** Every reading is kept and listed; the summary records how many readings there were and how far they spread.
- **Stored per position:** median position, `n_readings`, `spread_m`. `accuracy_m = max(median device accuracy, 2 x spread)`. The readings themselves are not uploaded.
- **Map colour follows accuracy:** green up to 5 m, amber 5-15 m, red over 15 m, grey when accuracy is unknown (map-digitised corners). QA flags are shown as an `!` icon, never as the colour.
- **QA:** `low_accuracy` starts at 10 m. Walked GPS paths keep their own behaviour (no extra capture per vertex) and store no reading summary, which is why those rows show `n_readings` as missing.
- Repeated readings reduce random scatter; they do not correct systematic GPS error, and they are not CORS/RTK. Validate against a known mark before claiming anything better than the reported figure.

## Map filters + analysis panel (Oct 4)
Open `/`. Filters: asset type, survey method, condition, quality (flagged/clean), region. "Region" = whole village or the current map view (pan/zoom and the panel updates). A named village/ward column is not in the data model yet; add one when real data has it.
API: `GET /assets` now also takes `survey_method` and `condition`; `GET /assets/facets` (dropdown values); `GET /assets/summary` (counts by type/method/condition/flag, accuracy, pipeline length). Summary reads stored flags and does not rerun QA. It loads up to 10,000 matching rows, fine for a village, move to SQL aggregates before district scale.
