-- Apply manually to an existing database BEFORE deploying polygon-capable code.
-- Existing Point tanks and LineString pipelines remain valid. No data rewrite.
-- Transactional: if validation fails, the old constraint is restored by rollback.
BEGIN;
ALTER TABLE assets DROP CONSTRAINT IF EXISTS geom_type_matches;
ALTER TABLE assets ADD CONSTRAINT geom_type_matches CHECK (
    ST_SRID(geom) = 4326 AND NOT ST_IsEmpty(geom) AND (
        (asset_type = 'pipeline' AND GeometryType(geom) = 'LINESTRING')
     OR (asset_type = 'tank' AND (
            GeometryType(geom) = 'POINT'
         OR (GeometryType(geom) = 'POLYGON' AND ST_IsValid(geom))
        ))
     OR (asset_type IN ('valve', 'source', 'pump', 'meter') AND GeometryType(geom) = 'POINT')
    )
);
COMMIT;
