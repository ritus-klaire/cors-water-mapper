# Tank polygons: replacement-file package

This package adds tank footprints only. Natural lakes/rivers, overlays and OSM conversion are not included.

These are complete changed/new files, not diffs. Copy the contents into the existing authenticated CORS repository, keeping the folder paths. This is an update package, not a whole repository. Do not replace your entire repository with it.

The base was recovered from the delivered Oct 3-4 PWA/filter/login build. GitHub was not used and the current checkout could not be compared directly. If you have edited these same files since then, compare and merge your edits before replacing them. No production site or database was changed.

## File summary

- `db/migrations/004_tank_polygons.sql`: replaces the named `geom_type_matches` constraint transactionally. Tank = Point or valid Polygon; pipeline = LineString; valve/source/pump/meter = Point; SRID stays 4326. Existing point tanks remain valid. It does not delete or rewrite records. If validation fails, stop and investigate; the transaction rolls back.
- `backend/app/ingest.py`: enforces the per-type rules and validates finite 2D WGS84 coordinates, closed nonzero-area valid rings and distinct line vertices. Preserves Polygon holes. A single-part tank MultiPolygon is unwrapped to Polygon; multiple disconnected parts are rejected rather than silently discarded or joined. No new OSM mappings. CSV remains Point/LineString WKT only; use GeoJSON for area imports.
- `backend/app/qa.py`: keeps all five rule codes and thresholds. `duplicate_point` now compares Point/Polygon centroids of the same asset type using the existing 1 m haversine distance. Pipelines stay excluded. Hole-aware centroid comparison is a candidate-duplicate check, not polygon overlap detection or proof that two tanks are identical. Other attribute/date/accuracy rules are unchanged.
- `backend/app/store.py`: flattens polygon rings when calculating in-memory map-view bounds. PostGIS already stores generic SRID-4326 geometry and needs no new insert/query shape. Preserves notes and login account methods.
- `backend/requirements.txt`: adds Shapely for polygon validity and centroids. Existing FastAPI, PostgreSQL, JWT and upload dependencies remain.
- `frontend/index.html`: water-blue polygon fill with red QA-flagged or green clean outlines. Clickable safe-text popups and selection details. Existing tank filters and analysis counts work for Point and Polygon tanks.
- `frontend/field.html`, `frontend/static/field.css`, `frontend/static/field.js`: tank Point/Area selector, tap-in-order map, close-ring button, undo last corner and clear, GPS centering, local queue save and existing authenticated retry/sync. Point and pipeline GPS capture remains available. No advanced geometry editor.
- `frontend/static/tank-geometry.js`: shared simple-ring closure/validation, rejecting repeated, collinear and self-crossing corners before saving. Server validation remains final.
- `frontend/sw.js`: new shell-cache version and local map-library files; IndexedDB name/version is unchanged, so existing pending uploads are preserved.
- `frontend/static/vendor/`: Leaflet 1.9.4 JS/CSS/images and its BSD license. Local files keep the corner map usable offline without caching third-party tiles.
- `tests/test_tank_polygons.py`: accept/reject, geometry-aware QA, holes, bbox, sync retry, auth roles, filters/counts and migration contract tests. Includes an optional disposable-local-PostGIS integration test.
- `tests/tank-geometry.test.cjs`: ring validation and polygon outbox retry tests.
- `scripts/smoke_tank_polygons.py`: repeatable local-only browser test for taps, closure, offline reload, persistent queue, sync, GPS point/pipeline regression, polygon colors, filters/counts and popups. Uses a separate in-memory API and temporary browser context.

## GPS path update (Oct 10)

For the new unified walked-GPS flow, choose **GPS path (open / closed area)**.
Save as-is means pipeline/LineString. Close polygon, then save means tank/Polygon.
No tile layer is loaded in this mode. See `README_GPS_PERIMETER.md` for the current
capture runbook, complete replacement list and new test results. Tank > Area
remains the map-tapped fallback; the older instructions below describe that mode.
The original package verification below is historical, not the GPS update result.

## Capture meaning and limits

Choose Tank > Area, pan to the correct tank (or Center map on GPS), tap at least three distinct corners in boundary order, then Close polygon. Fill known attributes and save. Clear or Undo before changing a closed boundary. Polygon holes can be imported but cannot be drawn in this simple field UI.

Map-tapped corners are `digitized_from_map`, not `handheld_gps`, CORS or RTK measurements. Centering the map with GPS does not give the boundary a known accuracy. Area captures store `accuracy_m=null`, so the unchanged QA rule correctly marks them `low_accuracy`. Verified survey polygons imported with their real method/accuracy can be clean.

Open `/field` online once so the app files are cached. Tiles need internet and are not cached/downloaded for offline use. Offline, the blank coordinate grid can still pan/zoom and accept corners, but do not guess an unseen tank boundary. Saved polygons survive reload and queue for retry. Unsaved corners do not survive reload. Export pending GeoJSON before clearing browser storage. Localhost works on a Mac; an actual phone needs HTTPS for service workers and GPS.

## Mac local update

1. Export any pending field uploads and make a backup/commit of your existing repository and database. Copy the replacement/new files into the same paths. Keep your existing `.env`, Docker Compose configuration, admin credentials and Render settings unchanged. Keep the existing Apple Silicon DB platform setting.
2. Start only the existing local DB if needed:

```sh
docker compose up -d db
```

3. Apply the migration to the existing local DB BEFORE starting the updated app:

```sh
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U cors -d cors < db/migrations/004_tank_polygons.sql
```

Existing databases should already have `001_init.sql`, `002_notes.sql` and `003_users.sql`. Existing Docker volumes do not rerun initialization scripts. A completely fresh volume runs migrations in filename order. Do not delete the volume to apply this change.

4. Rebuild/start the app to install the new dependency:

```sh
docker compose up -d --build
open http://localhost:8000/field
```

5. Close all installed-app tabs/windows, reopen online and reload. Let the new service worker install/activate. If an old UI persists, close all app windows once more and reopen. Do not clear site data merely to refresh the app, because that deletes pending surveys.
6. Log in as collector/admin and test Point and Area tanks. Save an area, confirm the tank filter and analysis count, and check its popup. Red is expected for map-digitized unknown accuracy. Test offline queue, reload and reconnection sync. Use a known location or a deliberately synthetic test footprint, never label a guessed footprint as a real surveyed asset.

## Tests

Run from the existing repo root, with the existing authenticated test configuration:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt pytest httpx playwright
python -m pytest -q
node --test tests/queue.test.cjs tests/tank-geometry.test.cjs
CHROME_PATH='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' python scripts/smoke_tank_polygons.py
```

The browser smoke writes screenshots under `test-artifacts/`; do not commit test screenshots unless desired. If Chrome is not installed, install a Playwright Chromium and adapt the executable path before running the browser smoke.

Optional real-DB check: set `TEST_DATABASE_URL` to a disposable LOCAL PostGIS test database, then run `python -m pytest -q tests/test_tank_polygons.py`. Do not point this test at Neon/production. Without that variable, the real-DB test intentionally skips.

Verification performed: 47 Python tests passed, 1 real-PostGIS test skipped; 8 Node tests passed; the local browser test passed. The mobile closed polygon, persisted offline queue and desktop red/green filled polygons/popups were inspected visually. Real PostGIS migration execution, Docker-on-Mac, actual phone hardware and production deployment were not tested here. One test-library deprecation warning does not affect the passing result.

## Hosted rollout, after local review

Your GitHub push auto-deploys the app but does NOT run this hand-applied migration on Neon. Before pushing the updated code, run `004_tank_polygons.sql` in the intended Neon database/branch SQL editor yourself, with a backup in place. It is compatible with the old app. Confirm the migration succeeds, then review and push the code. Do not push first and assume Render migrated the DB.

Leave existing authentication and cookie settings intact. No changes to `main.py`, auth routes, account roles, database connection settings, Docker Compose or the OSM converter are required. The same `/ingest/geojson` path is used.
