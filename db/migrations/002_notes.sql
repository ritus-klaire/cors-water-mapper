-- For databases created from the previous repo. Safe on a fresh database too.
ALTER TABLE assets ADD COLUMN IF NOT EXISTS notes text;
