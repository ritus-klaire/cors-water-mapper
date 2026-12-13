-- Survey methods recorded in the field, plus the source note for map-digitised and open-dataset records.
-- Apply manually to an existing database BEFORE deploying code that writes the new values.
-- Idempotent: safe to run more than once. Run this before the app serves the new recorder.
ALTER TABLE assets ADD COLUMN IF NOT EXISTS source_note text;

ALTER TABLE assets DROP CONSTRAINT IF EXISTS assets_survey_method_check;
ALTER TABLE assets ADD CONSTRAINT assets_survey_method_check
    CHECK (survey_method IS NULL OR survey_method IN (
        'cors_rtk', 'dgps', 'handheld_gps', 'digitized_from_map',
        'gnss_handheld', 'gnss_rtk', 'open_source_dataset'));

COMMENT ON COLUMN assets.source_note IS
  'Platform and date for a map-digitised or open-dataset record, e.g. "Bhuvan 2026-11-20". Free text, optional.';
