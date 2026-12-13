-- Repeated phone GPS readings: store only the per-asset summary.
-- Additive and idempotent. Existing rows keep NULL in both columns, which reads as
-- "no repeated-reading summary recorded" (walked paths, map-digitised corners, imports).
-- Apply manually to an existing database: Docker volumes do not rerun init scripts.
-- Run this BEFORE deploying code that reads the two columns.
ALTER TABLE assets ADD COLUMN IF NOT EXISTS n_readings integer;
ALTER TABLE assets ADD COLUMN IF NOT EXISTS spread_m numeric;
DO $$ BEGIN
    ALTER TABLE assets ADD CONSTRAINT assets_n_readings_positive
        CHECK (n_readings IS NULL OR n_readings > 0);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
    ALTER TABLE assets ADD CONSTRAINT assets_spread_m_non_negative
        CHECK (spread_m IS NULL OR spread_m >= 0);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
COMMENT ON COLUMN assets.n_readings IS 'Number of device GPS readings behind the stored position. Only the summary is kept, never the readings.';
COMMENT ON COLUMN assets.spread_m IS 'Largest distance in metres from the stored median position to any single reading in the same capture.';
