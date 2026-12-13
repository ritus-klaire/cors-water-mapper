from __future__ import annotations
import json
from datetime import date
from pathlib import Path
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from . import auth, qa
from .ingest import parse_csv, parse_geojson
from .store import make_store

app = FastAPI(title="CORS Rural Water Mapper", version="0.3.0")
auth.check_config()  # refuses to start without AUTH_SECRET
store = make_store()
auth.init(store)
app.include_router(auth.router)
VIEW = [Depends(auth.require("viewer"))]
COLLECT = [Depends(auth.require("collector"))]
ADMIN = [Depends(auth.require("admin"))]

def _json_safe(a: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in a.items()}

def _feature(a: dict) -> dict:
    a = _json_safe(a); g = a.pop("geometry")
    return {"type": "Feature", "id": a["asset_id"], "geometry": g, "properties": a}

def run_qa_and_store() -> dict:
    result = qa.run_qa(store.all_assets(), store.all_edges())
    store.set_flags(result["asset_flags"], result["edge_flags"])
    return result

def _ingest(assets, edges):
    store.upsert(assets, edges)
    result = run_qa_and_store()  # QA runs on every ingest
    return {"assets_ingested": len(assets), "edges_ingested": len(edges), "qa": result["summary"]}

@app.get("/health")
def health(): return {"status": "ok"}

@app.post("/ingest/csv", dependencies=ADMIN)
async def ingest_csv(file: UploadFile = File(...)):
    try:
        assets, edges = parse_csv((await file.read()).decode("utf-8-sig"))
    except (ValueError, KeyError) as e:
        raise HTTPException(422, str(e))
    return _ingest(assets, edges)

@app.post("/ingest/geojson", dependencies=COLLECT)
def ingest_geojson(body: dict):
    try:
        assets, edges = parse_geojson(body)
    except (ValueError, KeyError) as e:
        raise HTTPException(422, str(e))
    return _ingest(assets, edges)

def _bbox(bbox):
    if not bbox: return None
    try: bb = [float(x) for x in bbox.split(",")]; assert len(bb) == 4
    except Exception: raise HTTPException(422, "bbox must be minLon,minLat,maxLon,maxLat")
    return bb

@app.get("/assets", dependencies=VIEW)
def list_assets(asset_type: str | None = None, flagged: bool | None = None,
                survey_method: str | None = None, condition: str | None = None,
                bbox: str | None = Query(None, description="minLon,minLat,maxLon,maxLat"),
                limit: int = Query(1000, le=10000), offset: int = 0):
    rows = store.query(asset_type, flagged, _bbox(bbox), limit, offset, survey_method, condition)
    return {"type": "FeatureCollection", "features": [_feature(a) for a in rows]}

@app.get("/assets/facets", dependencies=VIEW)
def facets():
    """Distinct values for the filter dropdowns."""
    rows = store.all_assets()
    f = lambda k: sorted({r[k] for r in rows if r.get(k)})
    return {"asset_type": f("asset_type"), "survey_method": f("survey_method"), "condition": f("condition")}

@app.get("/assets/summary", dependencies=VIEW)
def summary(asset_type: str | None = None, flagged: bool | None = None,
            survey_method: str | None = None, condition: str | None = None, bbox: str | None = None):
    """Analysis panel numbers for the current filters. Reads stored flags, does not rerun QA."""
    rows = store.query(asset_type, flagged, _bbox(bbox), 10000, 0, survey_method, condition)
    def count(k):
        out: dict = {}
        for r in rows:
            key = r.get(k) or "missing"; out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))
    acc = [r["accuracy_m"] for r in rows if r.get("accuracy_m") is not None]
    flagged_n = sum(1 for r in rows if r.get("quality_flag") not in ("ok",))
    by_flag: dict = {}
    for r in rows:
        if r.get("quality_flag") not in ("ok", "unchecked", None):
            for part in str(r["quality_flag"]).replace(";", ",").split(","):
                part = part.strip()
                if part: by_flag[part] = by_flag.get(part, 0) + 1
    bands = {"green": 0, "amber": 0, "red": 0, "unknown": 0}
    for r in rows:
        a = r.get("accuracy_m")
        if a is None: bands["unknown"] += 1
        elif a <= 5: bands["green"] += 1
        elif a <= 15: bands["amber"] += 1
        else: bands["red"] += 1
    counts = [r["n_readings"] for r in rows if r.get("n_readings") is not None]
    ids = {r["asset_id"] for r in rows}
    edges = [e for e in store.all_edges() if e.get("from_asset") in ids and e.get("to_asset") in ids]
    return {"assets": len(rows), "flagged": flagged_n, "pct_flagged": round(100 * flagged_n / len(rows), 1) if rows else 0,
            "by_type": count("asset_type"), "by_survey_method": count("survey_method"), "by_condition": count("condition"),
            "by_flag": by_flag,
            "accuracy_m": {"n": len(acc), "mean": round(sum(acc)/len(acc), 3) if acc else None, "max": max(acc) if acc else None},
            "accuracy_bands": bands,
            "readings": {"assets_with_readings": len(counts), "total": sum(counts)},
            "pipeline_edges": len(edges), "pipeline_length_m": round(sum(e.get("length_m") or 0 for e in edges), 1)}

@app.get("/assets/{asset_id}", dependencies=VIEW)
def get_asset(asset_id: str):
    a = store.get(asset_id)
    if not a: raise HTTPException(404, "not found")
    return _feature(a)

@app.get("/edges", dependencies=VIEW)
def list_edges(): return store.all_edges()

@app.get("/qa/report", dependencies=VIEW)
def qa_report():
    """Recomputes flags on demand and returns the report."""
    return run_qa_and_store()

FRONT = next((d / "frontend" for d in Path(__file__).resolve().parents[:3] if (d / "frontend").exists()), Path("/nonexistent"))
if FRONT.exists():
    @app.get("/", include_in_schema=False)
    def index(): return FileResponse(FRONT / "index.html")

    app.mount("/static", StaticFiles(directory=FRONT / "static"), name="static")

    @app.get("/field", include_in_schema=False)
    def field(): return FileResponse(FRONT / "field.html")

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest(): return FileResponse(FRONT / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/sw.js", include_in_schema=False)
    def service_worker():
        return FileResponse(FRONT / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})
