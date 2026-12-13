# GPS path: pipeline or closed water area

This update goes on top of the tank-polygons package. These are COMPLETE changed/new files, not diffs or a whole repository. Copy into the existing repo at the same paths. Back up/commit first and export pending GeoJSON. If you edited these files since the tank package, merge rather than overwrite your edits.

## Record once; the ending action decides

1. Open `/field` online once, log in as collector/admin, then close/reopen the app so the updated offline shell is active. Do not clear site data to refresh the app; it deletes pending records.
2. Choose **GPS path (open / closed area)**. Fill Surveyed by.
3. Start GPS path recording. Walk safely along the route/boundary with the page visible. GPS vertices appear on a blank grid and in a list with latitude, longitude, device accuracy and time. No map tiles are requested, online or offline. Capture one GPS vertex is the manual alternative.
4. Pause to review. Undo last point removes the last vertex, even after closure. Clear removes the entire unsaved path. Moving away from the page pauses automatic recording; resume before continuing. Browser/OS restrictions mean recording in the background is not promised.
5. **Save as-is (pipeline)** saves at least two distinct GPS vertices as a pipeline LineString. It does not require closure.
6. **Close polygon**, then **Save closed water area (tank)** saves a tank Polygon. The last point connects to an exact copy of the first. Closure requires at least three well-separated GPS vertices, nonzero area and no crossing/touching boundary. Returning near the start does not add a duplicate final point; use Close polygon instead. Undo reopens the boundary and removes the last point.
7. Fill known attributes and save to the local queue. Saved records survive reload in the existing IndexedDB outbox. Unsaved paths do not. Sync now/reconnection uses the existing authenticated `/ingest/geojson`; an expired login keeps records until login succeeds. Export pending GeoJSON before clearing browser storage.

Changing capture/asset mode clears unsaved positions. A failed Close does not make an area: the button remains **Save as-is (pipeline)**, so review the validation message before choosing an ending action.

## Accuracy and offline limits

GPS paths are `handheld_gps`, never CORS/RTK or map-digitized. `accuracy_m` is the largest device-reported accuracy among the retained recorded vertices; individual fixes remain visible during capture. Skipped nearby/invalid readings are not boundary vertices. GPS accuracy is an estimate, not verified survey precision. Typical phone accuracy exceeds the unchanged 1 m QA threshold and will be red/flagged. Other QA rules still apply even with a good accuracy estimate.

To reduce same-spot jitter, a candidate must be farther from every retained vertex than **max(3 m, sum of the two accuracy estimates)**. This is a conservative heuristic, not proof of movement. Poor accuracy can prevent small tanks or short segments from getting three separated vertices; wait for a better fix, record safe well-spaced boundary vertices or use a verified external survey. Do not invent accuracy to force acceptance. Straight/collinear and self-crossing boundaries are rejected, not repaired silently.

GPS recording needs HTTPS on a phone (localhost is allowed on a computer) and location permission. Open online once before going offline so all shell assets are cached. Offline GPS availability is device-dependent. Blank-grid drawing is optional: list, recording and closure work even if Leaflet is unavailable. No offline tiles or tile downloads were added.

Tank > Area remains the map-tapped fallback (`digitized_from_map`, unknown accuracy). Tank Point and other point assets still use one GPS position. Existing map rendering/filter/QA support is unchanged.

## Complete replacements/new files

- `frontend/field.html`: unified GPS path choice, Start/Pause/manual capture, ending-action labels and usage hints.
- `frontend/static/field.js`: GPS watch lifecycle, per-fix list, no-tile path preview, open pipeline vs closed tank save, undo/clear, stale-callback protection and existing queue/auth sync.
- `frontend/static/tank-geometry.js`: shared GPS fix checks, metre-based jitter spacing, polygon closure/validation and worst retained accuracy.
- `frontend/static/field.css`: wrapping/readability for fix list and controls.
- `frontend/sw.js`: v5 cache name so the updated field shell is installed. IndexedDB name/version unchanged.
- `tests/gps-perimeter.test.cjs`: GPS geometry, jitter, invalid fixes, crossing/touching, retry and login-expiry regressions.
- `tests/test_gps_perimeter.py`: unchanged importer/QA accepts GPS tank polygons and pipeline lines with honest accuracy/method.
- `scripts/smoke_gps_perimeter.py`: local-only browser test; default local fixture or `--real-api` for actual FastAPI/auth in memory.
- This runbook and updated `README_TANK_POLYGONS.md`.

**No backend file, dependency, DB migration or deployment configuration changes are needed for this update.** Existing `004_tank_polygons.sql` must already be applied before polygon uploads; that prerequisite belongs to the earlier tank package. Keep your now-working pinned requirements and Docker download settings unchanged. No new migration is shipped or run here.

## Local update and checks

Copy the replacements, then use the existing local Docker setup:

```sh
docker compose up -d --build
open http://localhost:8000/field
```

Close installed-app windows and reopen online after the cache update. Verify the **GPS path** choice appears. Test a deliberately synthetic path first, not an invented real survey: two vertices saved as-is becomes pipeline; three or more closed becomes tank area. Test offline save, reload, then login/sync. Recheck on the actual phone before field use.

From the existing repository root, using your normal test environment:

```sh
node --test tests/tank-geometry.test.cjs tests/gps-perimeter.test.cjs
python -m pytest -q tests/test_tank_polygons.py tests/test_gps_perimeter.py
PYTHONPATH=. CHROME_PATH='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' python scripts/smoke_gps_perimeter.py --real-api
```

The smoke needs Playwright installed and local Chrome. Use `/usr/bin/google-chrome` on Linux. It starts a separate in-memory local app with test-only credentials, mocked GPS and temporary browser storage. It never uses Neon or production. The default smoke fixture is useful when the full backend cannot be started; `--real-api` tests actual auth cookies/routes.

## Verification on this update

- **12 Node tests passed** (9 new GPS/outbox tests plus 3 existing tank tests).
- **33 Python tests passed, 1 skipped** (30 existing polygon regressions plus 3 GPS/importer/QA tests; disposable local PostGIS test skipped because no test DSN was supplied).
- **Browser smoke passed in both fixture and real FastAPI/auth-in-memory modes**: zero tiles in GPS mode, offline service-worker reload, watched mocked GPS/jitter filtering, exact ring closure/worst accuracy, actual IndexedDB persistence/reload, open pipeline, login expiry/retry, undo/clear and stale callback protection, crossing rejection, point capture, tap fallback, and GPS controls with Leaflet unavailable.
- Inspected mobile blank-grid polygon, point list/accuracy, closure/save controls and offline queue screenshots.

One test-library deprecation warning occurred. Actual phone hardware GPS, Docker on the user's Mac, real PostGIS execution, Neon migration and production deployment were not tested here. No live site, repository or database was changed.
