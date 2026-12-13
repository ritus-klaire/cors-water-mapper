"""QA engine: pure Python, no DB needed. Same code runs on ingest, on demand, and in tests.

Rules (codes written into quality_flag, comma separated; 'ok' if none):
  missing_attributes  required attribute blank for the asset type
  survey_old          surveyed_at older than MAX_SURVEY_AGE_YEARS (or missing)
  low_accuracy        accuracy_m worse than MAX_ACCURACY_M (or missing)
  duplicate_point     same-type Point/Polygon centroid within DUPLICATE_RADIUS_M of another asset
  dangling_edge       (edges) from/to asset or pipeline_asset does not exist
Thresholds are starting values, not validated.
MAX_ACCURACY_M is 10 m because field records come from repeated phone GPS readings,
not a survey receiver: below 10 m the flag would fire on almost every phone capture.
"""
from __future__ import annotations
import math
from shapely.geometry import shape
from datetime import date

MAX_SURVEY_AGE_YEARS = 3
MAX_ACCURACY_M = 10.0
DUPLICATE_RADIUS_M = 1.0
REQUIRED = {
    "pipeline": ("material", "diameter_mm", "install_year", "condition"),
    "valve": ("material", "diameter_mm", "install_year", "condition"),
    "pump": ("material", "diameter_mm", "install_year", "condition"),
    "meter": ("material", "diameter_mm", "install_year", "condition"),
    "tank": ("material", "install_year", "condition"),
    "source": ("material", "install_year", "condition"),
}

def haversine_m(a, b):
    """a, b = (lon, lat) in degrees."""
    R = 6371000.0
    p1, p2 = math.radians(a[1]), math.radians(b[1])
    dp, dl = p2 - p1, math.radians(b[0] - a[0])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))

def _blank(v):
    return v is None or (isinstance(v, str) and not v.strip())

def _years_between(d: date, ref: date) -> float:
    return (ref - d).days / 365.25

def check_assets(assets: list[dict], today: date | None = None) -> dict[str, list[str]]:
    """assets: dicts with asset_id, asset_type, geometry (GeoJSON-like), and attribute fields.
    Returns {asset_id: [codes]}."""
    today = today or date.today()
    flags: dict[str, list[str]] = {a["asset_id"]: [] for a in assets}
    for a in assets:
        f = flags[a["asset_id"]]
        if any(_blank(a.get(k)) for k in REQUIRED.get(a["asset_type"], ())):
            f.append("missing_attributes")
        s = a.get("surveyed_at")
        if _blank(s) or _years_between(s, today) > MAX_SURVEY_AGE_YEARS:
            f.append("survey_old")
        acc = a.get("accuracy_m")
        if _blank(acc) or float(acc) > MAX_ACCURACY_M:
            f.append("low_accuracy")
    # Keep pipelines excluded, as before. Polygon centroid respects holes and is
    # independent of ring start/order. Distance remains in metres via haversine.
    pts = [a for a in assets if a["geometry"]["type"] in ("Point", "Polygon")]
    centers = {a["asset_id"]: list(shape(a["geometry"]).centroid.coords)[0] for a in pts}
    for i, a in enumerate(pts):
        for b in pts[i + 1:]:
            if a["asset_type"] == b["asset_type"] and haversine_m(
                    centers[a["asset_id"]], centers[b["asset_id"]]) <= DUPLICATE_RADIUS_M:
                for x in (a, b):
                    if "duplicate_point" not in flags[x["asset_id"]]:
                        flags[x["asset_id"]].append("duplicate_point")
    return flags

def check_edges(edges: list[dict], asset_ids: set[str]) -> dict[str, list[str]]:
    out = {}
    for e in edges:
        bad = [e["from_asset"], e["to_asset"]] + ([e["pipeline_asset"]] if not _blank(e.get("pipeline_asset")) else [])
        out[e["edge_id"]] = ["dangling_edge"] if any(x not in asset_ids for x in bad) else []
    return out

def label(codes: list[str]) -> str:
    return ",".join(codes) if codes else "ok"

def run_qa(assets, edges, today=None) -> dict:
    """Full run. Returns per-record flags plus a summary report."""
    af = check_assets(assets, today)
    ef = check_edges(edges, {a["asset_id"] for a in assets})
    by_rule: dict[str, list[str]] = {}
    for rid, codes in {**af, **ef}.items():
        for c in codes:
            by_rule.setdefault(c, []).append(rid)
    flagged_assets = sum(1 for c in af.values() if c)
    return {
        "asset_flags": {k: label(v) for k, v in af.items()},
        "edge_flags": {k: label(v) for k, v in ef.items()},
        "summary": {
            "assets_total": len(af), "assets_flagged": flagged_assets, "assets_clean": len(af) - flagged_assets,
            "edges_total": len(ef), "edges_flagged": sum(1 for c in ef.values() if c),
            "by_rule": {k: sorted(v) for k, v in sorted(by_rule.items())},
            "thresholds": {"max_survey_age_years": MAX_SURVEY_AGE_YEARS, "max_accuracy_m": MAX_ACCURACY_M,
                           "duplicate_radius_m": DUPLICATE_RADIUS_M},
        },
    }
