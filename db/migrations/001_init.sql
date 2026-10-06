-- CORS Rural Infrastructure Mapping: water asset schema (PostgreSQL 14+ / PostGIS 3+)
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS assets (
    asset_id      text PRIMARY KEY,
    asset_type    text NOT NULL CHECK (asset_type IN ('pipeline','valve','tank','source','pump','meter')),
    geom          geometry(Geometry, 4326) NOT NULL,          -- WGS84 lon/lat
    survey_method text CHECK (survey_method IN ('cors_rtk','dgps','handheld_gps','digitized_from_map')),
    accuracy_m    numeric CHECK (accuracy_m >= 0),            -- reported accuracy, metres
    surveyed_at   date,
    surveyed_by   text,
    material      text,
    diameter_mm   integer CHECK (diameter_mm > 0),
    install_year  integer CHECK (install_year BETWEEN 1800 AND 2100),
    condition     text,
    notes         text,
    quality_flag  text NOT NULL DEFAULT 'unchecked',          -- 'ok' or comma list of rule codes
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT geom_type_matches CHECK (
        (asset_type = 'pipeline' AND GeometryType(geom) = 'LINESTRING')
     OR (asset_type <> 'pipeline' AND GeometryType(geom) = 'POINT'))
);
CREATE INDEX IF NOT EXISTS assets_geom_gix ON assets USING GIST (geom);
CREATE INDEX IF NOT EXISTS assets_type_idx ON assets (asset_type);
CREATE INDEX IF NOT EXISTS assets_flag_idx ON assets (quality_flag);

-- No foreign keys on purpose: real field data arrives messy, and a dangling reference
-- is a QA finding (rule: dangling_edge), not an insert error.
CREATE TABLE IF NOT EXISTS network_edges (
    edge_id        text PRIMARY KEY,
    from_asset     text NOT NULL,
    to_asset       text NOT NULL,
    length_m       numeric CHECK (length_m >= 0),
    pipeline_asset text,
    quality_flag   text NOT NULL DEFAULT 'unchecked'
);
CREATE INDEX IF NOT EXISTS edges_from_idx ON network_edges (from_asset);
CREATE INDEX IF NOT EXISTS edges_to_idx ON network_edges (to_asset);
