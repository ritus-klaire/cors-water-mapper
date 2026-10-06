"""Parse CSV / GeoJSON into normalized asset and edge dicts."""
from __future__ import annotations
import csv, io, re
from datetime import date

ASSET_TYPES = {"pipeline", "valve", "tank", "source", "pump", "meter"}
METHODS = {"cors_rtk", "dgps", "handheld_gps", "digitized_from_map"}

def parse_wkt(wkt: str) -> dict:
    m = re.match(r"\s*(POINT|LINESTRING)\s*\((.*)\)\s*$", wkt, re.I)
    if not m:
        raise ValueError(f"unsupported WKT: {wkt!r}")
    pairs = [tuple(float(x) for x in p.split()) for p in m.group(2).split(",")]
    if m.group(1).upper() == "POINT":
        return {"type": "Point", "coordinates": list(pairs[0])}
    return {"type": "LineString", "coordinates": [list(p) for p in pairs]}

def _num(v, cast):
    return None if v is None or str(v).strip() == "" else cast(v)

def _date(v):
    return None if v is None or str(v).strip() == "" else date.fromisoformat(str(v).strip())

def _txt(v):
    return None if v is None or str(v).strip() == "" else str(v).strip()

def normalize_asset(r: dict, geometry: dict) -> dict:
    t = (_txt(r.get("asset_type")) or "").lower()
    if t not in ASSET_TYPES:
        raise ValueError(f"asset {r.get('asset_id')}: bad asset_type {t!r}")
    sm = _txt(r.get("survey_method"))
    if sm and sm not in METHODS:
        raise ValueError(f"asset {r.get('asset_id')}: bad survey_method {sm!r}")
    if not _txt(r.get("asset_id")):
        raise ValueError("asset without asset_id")
    if (t == "pipeline") != (geometry["type"] == "LineString"):
        raise ValueError(f"asset {r['asset_id']}: {t} cannot have {geometry['type']} geometry")
    return {
        "asset_id": _txt(r["asset_id"]), "asset_type": t, "geometry": geometry, "survey_method": sm,
        "accuracy_m": _num(r.get("accuracy_m"), float), "surveyed_at": _date(r.get("surveyed_at")),
        "surveyed_by": _txt(r.get("surveyed_by")), "material": _txt(r.get("material")),
        "diameter_mm": _num(r.get("diameter_mm"), int), "install_year": _num(r.get("install_year"), int),
        "condition": _txt(r.get("condition")), "notes": _txt(r.get("notes")),
    }

def normalize_edge(r: dict) -> dict:
    return {"edge_id": _txt(r.get("edge_id")), "from_asset": _txt(r.get("from_asset")),
            "to_asset": _txt(r.get("to_asset")), "length_m": _num(r.get("length_m"), float),
            "pipeline_asset": _txt(r.get("pipeline_asset"))}

def parse_csv(text: str):
    """One file; record_type column = 'asset' | 'edge'."""
    assets, edges = [], []
    for r in csv.DictReader(io.StringIO(text)):
        kind = (r.get("record_type") or "asset").strip().lower()
        if kind == "edge":
            edges.append(normalize_edge(r))
        else:
            assets.append(normalize_asset(r, parse_wkt(r["geometry_wkt"])))
    return assets, edges

def parse_geojson(obj: dict):
    """FeatureCollection (properties = asset fields) plus optional top-level 'edges' list."""
    assets = [normalize_asset({**f.get("properties", {}), "asset_id": f.get("properties", {}).get("asset_id") or f.get("id")},
                              f["geometry"]) for f in obj.get("features", [])]
    edges = [normalize_edge(e) for e in obj.get("edges", [])]
    return assets, edges
