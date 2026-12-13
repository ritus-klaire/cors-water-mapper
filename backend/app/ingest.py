"""Parse CSV / GeoJSON into normalized asset and edge dicts."""
from __future__ import annotations
import csv, io, re, math
from shapely.geometry import shape
from shapely.validation import explain_validity
from datetime import date

ASSET_TYPES = {"pipeline", "valve", "tank", "source", "pump", "meter"}
METHODS = {"cors_rtk", "dgps", "handheld_gps", "digitized_from_map",
           "gnss_handheld", "gnss_rtk", "open_source_dataset"}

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

def _count(v):
    """Optional whole number of readings behind a position (repeated-reading summary)."""
    try:
        n = _num(v, float)
    except (TypeError, ValueError):
        raise ValueError("n_readings must be a whole number of readings, 1 or more")
    if n is None:
        return None
    if not math.isfinite(n) or n < 1 or n != int(n):
        raise ValueError("n_readings must be a whole number of readings, 1 or more")
    return int(n)

def _metres(v):
    """Optional non-negative distance in metres (spread of a repeated-reading capture)."""
    try:
        x = _num(v, float)
    except (TypeError, ValueError):
        raise ValueError("spread_m must be a finite number of metres, 0 or more")
    if x is None:
        return None
    if not math.isfinite(x) or x < 0:
        raise ValueError("spread_m must be a finite number of metres, 0 or more")
    return x

def validate_geometry(asset_type: str, geometry: dict) -> dict:
    """WGS84, 2D only. Single-part MultiPolygon is unwrapped without losing area.

    Disconnected MultiPolygons are rejected: the tank model stores one Polygon,
    so selecting only one part or drawing a hull would silently change the survey.
    """
    if not isinstance(geometry, dict):
        raise ValueError("asset geometry must be a GeoJSON object")
    kind = geometry.get("type")
    coords = geometry.get("coordinates")
    if kind == "MultiPolygon":
        if asset_type != "tank" or not isinstance(coords, list) or len(coords) != 1:
            raise ValueError("Only single-part tank MultiPolygons are supported; split disconnected parts into separate tanks")
        kind, coords = "Polygon", coords[0]
    allowed = {"LineString"} if asset_type == "pipeline" else ({"Point", "Polygon"} if asset_type == "tank" else {"Point"})
    if kind not in allowed:
        raise ValueError(f"{asset_type} cannot have {kind} geometry")

    def position(c):
        if not isinstance(c, (list, tuple)) or len(c) != 2:
            raise ValueError("Coordinates must be [longitude, latitude], without altitude")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in c):
            raise ValueError("Coordinates must be finite numbers")
        if not (-180 <= c[0] <= 180 and -90 <= c[1] <= 90):
            raise ValueError("Coordinates must be WGS84 longitude/latitude")
        return [float(c[0]), float(c[1])]

    if kind == "Point":
        coords = position(coords)
    elif kind == "LineString":
        if not isinstance(coords, (list, tuple)) or len(coords) < 2:
            raise ValueError("Pipeline needs at least two vertices")
        coords = [position(c) for c in coords]
        if len({tuple(c) for c in coords}) < 2:
            raise ValueError("Pipeline needs two distinct vertices")
    else:
        if not isinstance(coords, (list, tuple)) or not coords:
            raise ValueError("Tank Polygon needs an exterior ring")
        rings = []
        for ring in coords:
            if not isinstance(ring, (list, tuple)) or len(ring) < 4:
                raise ValueError("Polygon ring needs three corners plus the closing corner")
            ring = [position(c) for c in ring]
            if ring[0] != ring[-1]:
                raise ValueError("Polygon rings must be explicitly closed")
            if len({tuple(c) for c in ring[:-1]}) < 3:
                raise ValueError("Polygon needs three distinct corners")
            rings.append(ring)
        coords = rings
    normalized = {"type": kind, "coordinates": coords}
    geom = shape(normalized)
    if geom.is_empty or not geom.is_valid or (kind == "Polygon" and geom.area <= 0):
        raise ValueError("Invalid geometry: " + explain_validity(geom))
    return normalized


def normalize_asset(r: dict, geometry: dict) -> dict:
    t = (_txt(r.get("asset_type")) or "").lower()
    if t not in ASSET_TYPES:
        raise ValueError(f"asset {r.get('asset_id')}: bad asset_type {t!r}")
    sm = _txt(r.get("survey_method"))
    if sm and sm not in METHODS:
        raise ValueError(f"asset {r.get('asset_id')}: bad survey_method {sm!r}")
    if not _txt(r.get("asset_id")):
        raise ValueError("asset without asset_id")
    geometry = validate_geometry(t, geometry)
    try:
        n_readings, spread_m = _count(r.get("n_readings")), _metres(r.get("spread_m"))
    except ValueError as e:
        raise ValueError(f"asset {_txt(r.get('asset_id'))}: {e}")
    return {
        "asset_id": _txt(r["asset_id"]), "asset_type": t, "geometry": geometry, "survey_method": sm,
        "accuracy_m": _num(r.get("accuracy_m"), float), "n_readings": n_readings, "spread_m": spread_m,
        "surveyed_at": _date(r.get("surveyed_at")),
        "surveyed_by": _txt(r.get("surveyed_by")), "material": _txt(r.get("material")),
        "diameter_mm": _num(r.get("diameter_mm"), int), "install_year": _num(r.get("install_year"), int),
        "condition": _txt(r.get("condition")), "notes": _txt(r.get("notes")),
        "source_note": _txt(r.get("source_note")),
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
    if not isinstance(obj, dict) or obj.get("type") != "FeatureCollection" or not isinstance(obj.get("features"), list):
        raise ValueError("Expected a GeoJSON FeatureCollection with a features list")
    if obj.get("crs"):
        raise ValueError("Reproject to WGS84 longitude/latitude and omit legacy crs before import")
    for f in obj["features"]:
        if not isinstance(f, dict) or f.get("type") != "Feature" or not isinstance(f.get("properties"), dict):
            raise ValueError("Each feature needs a properties object and Feature type")
    assets = [normalize_asset({**f.get("properties", {}), "asset_id": f.get("properties", {}).get("asset_id") or f.get("id")},
                              f["geometry"]) for f in obj.get("features", [])]
    edges = [normalize_edge(e) for e in obj.get("edges", [])]
    return assets, edges
