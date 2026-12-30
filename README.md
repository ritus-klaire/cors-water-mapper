# Rural Infrastructure Mapping Prototype for the CORS Hackathon:

It includes- 
1. a phone field app that records a village's water assets
2. FastAPI + PostGIS backend for storage
3. Map for visualisation and that flags weak or incomplete records automatically

The bundled sample data is synthetic.

## Live demo

**https://cors-water-mapper.onrender.com**

Points to remember:
1. The app runs on a free host, so it sleeps after about 15 minutes idle. The first open can take up to a minute to wake. If the page looks stuck, wait a minute and reload once.
2. The login box appears over the map on first load. Everything behind it needs a login; the page shells and `/docs` do not.
3. Records saved from the field page go into the shared demo database.

## What a new user does

1. Open the demo URL and log in. Evaluator login details are provided with the submission. The map is at `/`, the field recorder at `/field` (linked in the header and the menu).
2. On `/field`, pick an asset type and fill **Surveyed by**. For a pipeline or a walked tank boundary choose **GPS path (open / closed area)**.
3. **Capture GPS position (60 s)** records about one fix per second and keeps the median position. A GPS path adds a vertex as you walk; pause to review, undo the last point, or clear.
4. Saving as-is makes a pipeline. Closing the path (3+ separated vertices, no crossing) and saving makes a tank area. A tank can also be a single point, or an area tapped on the map as a fallback.
5. Fill known attributes and save. The record goes to the phone's local queue first, then syncs. **Sync now** retries; records stay queued while offline or logged out.

Only the field shell works offline. Map tiles are online only, and there is no background sync after the app is closed; reopen it to upload.

## Data model, in brief

`assets` (one row per feature, WGS84 SRID 4326):

- `asset_id`, `asset_type` in pipeline, valve, tank, source, pump, meter
- `geom`: Point for most assets, LineString for pipelines, Point or Polygon for tanks
- `survey_method`: `handheld_gps`, `gnss_handheld`, `gnss_rtk`, `digitized_from_map`, `open_source_dataset`, plus `cors_rtk` and `dgps` for imports
- `accuracy_m`, `surveyed_at`, `surveyed_by`, `material`, `diameter_mm`, `install_year`, `condition`, `notes`
- `n_readings`, `spread_m`: the repeated-reading summary (how many fixes, how far they spread). Only the summary is stored, never the individual readings.
- `source_note`: platform and date for map-digitised or open-dataset records, e.g. "Bhuvan 2026-11-20"
- `quality_flag`: `ok`, `unchecked`, or a comma-separated list of rule codes

`network_edges`: `from_asset`, `to_asset`, `length_m`, `pipeline_asset`, `quality_flag`. There are no foreign keys on purpose: a dangling reference is a QA finding, not a rejected insert.

Natural lakes and rivers are not assets. They are planned as a display-only overlay with no QA and no field capture.

## QA rules and map colours

QA runs after every ingest and on demand at `GET /qa/report`. Flags are server-derived, never client-supplied.

| Code | Rule (starting thresholds, in `backend/app/qa.py`) |
|---|---|
| `missing_attributes` | required attributes empty |
| `survey_old` | survey date missing, or more than 3 years ago |
| `low_accuracy` | accuracy worse than 10 m, or missing |
| `duplicate_point` | same asset type within 1 m (Point and tank centroid) |
| `dangling_edge` | edge references a missing asset |

`low_accuracy` starts at 10 m because field positions come from repeated phone GPS readings, not a survey receiver; a 1 m limit flagged almost every phone capture. Thresholds are starting values (not validated).

Map colour follows the stored accuracy: green up to 5 m, amber 5 to 15 m, red over 15 m, grey when accuracy is unknown (map-tapped corners). A QA flag shows as a separate `!` marker.

The map page has a collapsed **Filters** panel (asset type, survey method, condition, quality, region = whole village or current map view), an **Assets Summary** panel with counts and accuracy bands, **Flags by rule**, and a **Selected** panel for the clicked asset. The summary reads stored flags and does not rerun QA.

## Hardware limit: phone GPS only, no CORS correction

- Recording hardware is smartphone GPS. No external GNSS or RTK receiver is available.
- A one-month Survey of India RTK1 subscription was bought, but RTK1 delivers real-time corrections to a receiver, and there is no receiver to feed. It is not used by the app.
- Raw GNSS logging was tested on 2 phones: about 46 seconds of data, 2,090 measurements, none with usable carrier phase. Post-processing a phone's own data against CORS is therefore not feasible on the available devices.
- So no CORS correction is applied to any position and no centimetre-level accuracy is achieved with available hardware.
- Repeated readings (60 s per point, 20 s per pipeline vertex) reduce random scatter. They do not correct systematic GPS error. Stored accuracy is the larger of the median device-reported accuracy and twice the spread.
- Accuracy has not been validated against a surveyed reference mark. The figure shown is what the device reports, not a proven one.
- Upgrade path, written up in the submission documents but not built: a borrowed or rented CORS-connected receiver for the points that need survey accuracy, used by a verification team rather than every user.

## Run locally

```sh
docker compose up --build          # PostGIS on :5432 (schema auto-applied), API on :8000
python scripts/load_sample.py      # asks for the admin login (local default: admin / local-dev-password-1)
open http://localhost:8000         # map; /field for the recorder; /docs for the API
```

No Docker: run the API with the in-memory store (data resets on restart).

```sh
pip install -r backend/requirements.txt
AUTH_SECRET=any-random-string-of-32-or-more-characters ADMIN_USERNAME=admin ADMIN_PASSWORD=local-dev-password-1 COOKIE_SECURE=0 STORE=memory uvicorn backend.app.main:app --reload
python scripts/load_sample.py
```

On Windows PowerShell set each variable first, e.g. `$env:AUTH_SECRET="..."`, then run `uvicorn`.

Existing Docker volumes do not rerun the init scripts, so apply new migrations before using a version that needs them:

```sh
docker compose exec -T db psql -U cors -d cors < db/migrations/004_tank_polygons.sql
docker compose exec -T db psql -U cors -d cors < db/migrations/005_repeated_readings.sql
docker compose exec -T db psql -U cors -d cors < db/migrations/006_survey_methods.sql
```

Never `docker compose down -v` unless you mean to wipe the database.

## Tests

```sh
python -m pytest -q                     # API, QA, PWA, auth, tank polygons, repeated readings, survey methods
node --test tests/queue.test.cjs tests/tank-geometry.test.cjs tests/gps-perimeter.test.cjs tests/repeated-readings.test.cjs
pip install playwright
python scripts/smoke_pwa.py             # installed Chrome at /usr/bin/google-chrome
python scripts/smoke_auth.py            # login screens + offline record survives an expired login
python scripts/smoke_tank_polygons.py
python scripts/smoke_gps_perimeter.py   # add --real-api to test actual auth cookies and routes
```

The browser smokes start an isolated localhost API with `STORE=memory` and mocked device coordinates. They exercise a real service worker and IndexedDB: offline reload, saved-queue persistence, backup export, reconnection sync, notes, point/line/polygon geometry, device accuracy and denied permission. They do not prove real phone GNSS quality or PostGIS behaviour. Change the Chrome path and screenshot destination for another OS.

## API

| Route | Role | Purpose |
|---|---|---|
| `GET /health` | public | liveness, no database access |
| `POST /auth/login`, `/auth/logout`, `GET /auth/me`, `POST /auth/password` | public / self | session |
| `POST /auth/users`, `GET /auth/users`, `POST /auth/users/{name}/disable` | admin | user management |
| `POST /ingest/csv` | admin | file upload, `record_type` column = asset or edge, geometry as WKT (Point/LineString only) |
| `POST /ingest/geojson` | collector | FeatureCollection, optional top-level `edges` array; use this for areas |
| `GET /assets` | viewer | GeoJSON, filters: `asset_type`, `survey_method`, `condition`, `flagged`, `bbox`, `limit`, `offset` |
| `GET /assets/facets`, `GET /assets/summary`, `GET /assets/{id}`, `GET /edges` | viewer | dropdown values, counts, one asset, edges |
| `GET /qa/report` | viewer | recompute all flags and return the report |

CSV import is Point and LineString WKT only; tank areas must come in as GeoJSON. A single-part tank MultiPolygon is unwrapped to Polygon, and multiple disconnected parts are rejected.

## Deploy (Render + Neon)

Free web service on Render from this repo (Docker), Neon Postgres with PostGIS.

Environment on the host: `DATABASE_URL` (pooled URI from the Neon production branch, `sslmode=require`), `STORE=postgis`, `PORT=8000`, `AUTH_SECRET` (32+ random characters; the app refuses to start without it), `ADMIN_USERNAME`, `ADMIN_PASSWORD` (12+ characters, delete once the admin exists). Leave `COOKIE_SECURE` unset on HTTPS; `COOKIE_SECURE=0` is for plain-http local use only. Changing `AUTH_SECRET` logs everyone out.

Migrations `001` to `006` are one-time per database, run by hand in the Neon SQL editor or with `psql`. The app also applies the users table and the `005`/`006` column and constraint changes itself on first use, so an un-migrated database does not break the map or the recorder.

Render's free web service spins down after 15 idle minutes and waking can take about a minute, which is longer than the field app's sync timeout. Queued records stay safe; open the map first, then sync.

Scale path:

1. Managed PostGIS on a paid plan.
2. Connection pooling (PgBouncer or the provider's pooler) instead of a connection per request.
3. Two or more stateless API instances behind a load balancer; bulk ingest moved to a worker queue.
4. Vector tiles (`ST_AsMVT` or pg_tileserv/Martin) with MapLibre GL once there are lakhs of features.
5. A real migration tool (Alembic or sqitch) and an audit trail beside the current migration files.

## Repo layout

```
backend/app/        main.py (routes), auth.py (users, roles, tokens), ingest.py (CSV/GeoJSON parsing),
                    qa.py (the five rules), store.py (PostGIS + in-memory stores)
db/migrations/      001_init, 002_notes, 003_users, 004_tank_polygons, 005_repeated_readings, 006_survey_methods
frontend/           index.html (map + analysis), field.html (field recorder), sw.js, manifest,
                    static/auth.js (login overlay), static/field.js, static/queue.js (IndexedDB outbox),
                    static/tank-geometry.js (ring validation), static/vendor (Leaflet 1.9.4 + its licence)
data/               village_water_assets_sample.csv (14 assets, 7 edges, 4 planted flaws)
scripts/            load_sample.py, make_sample.py, the browser smoke tests
tests/              pytest suites and Node tests for the queue and geometry
```

## Known limits

- QA re-checks the whole table on each run, which suits one village. The duplicate check is O(n^2) in Python; move it to a PostGIS `ST_DWithin` self-join before district scale.
- Summary and asset queries load up to 10,000 rows in memory; replace with SQL aggregates before district scale.
- No server-side survey audit trail, no email password reset, no rate limit shared across instances, no HTTPS enforcement in the app itself (the host supplies HTTPS).
- No named village or ward column yet; "region" means the whole dataset or the current map view.
- Walked-perimeter tank capture is covered by automated browser runs with mocked GPS. A real outdoor walk of the final build has not been recorded, so treat polygon accuracy from a phone as unproven.
- Point and pipeline capture, offline queue and sync were tested on a real Android phone.
- Map-tapped tank corners are `digitized_from_map` with unknown accuracy, so they are flagged `low_accuracy` by design.
- Only the field shell works offline. Tiles, the map page and background sync do not. Before clearing browser data, changing the app address or reinstalling, use **Export pending GeoJSON**. Anything still in the queue exists only on that phone.

## Licence and attribution

MIT Licence, (c) 2026 Ritu K. The full text is in `LICENSE.txt` at the repo root.

- Leaflet 1.9.4 is bundled under its BSD 2-Clause licence; the text is at `frontend/static/vendor/LEAFLET-LICENSE.txt`. The map page also loads Leaflet from the unpkg CDN.
- Map tiles and OpenStreetMap-derived records: (c) OpenStreetMap contributors, available under the Open Database License (ODbL). Any database derived from them, including an exported GeoJSON of the imported tanks, is offered under ODbL. Field records collected with the app are the author's own and are not affected. The public tile server is a limited service with a usage policy, so no bulk or offline tile downloading.
- Server dependencies: FastAPI and PyJWT (MIT), uvicorn, httpx and Shapely (BSD-3-Clause), python-multipart (Apache-2.0), psycopg2 (LGPL-3.0, used unmodified), PostgreSQL (PostgreSQL Licence), PostGIS (GPL-2.0, used unmodified as a separate server process). The Python 3.11 and PostGIS 16/3.4 base images, and the transitive Python packages they install, keep their own upstream licences.
- Test-only tools named in this README (pytest, Playwright) are not shipped with the app and keep their own licences.
- Sample data in `data/` is synthetic and contains no real survey or personal data.
