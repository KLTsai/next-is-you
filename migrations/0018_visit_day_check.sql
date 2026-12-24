-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it never reads the columns); new code does not run on the old schema, because it reads them to check a running visit on its day
-- Issue #484: on the visit day a running visit's clinic is checked once against
-- the clinic schedule. `preflight_last_checked_date` cannot carry this: a visit
-- the daily recheck already marked that day is still owed the check. Start clears
-- it. No row needs filling in: 0 means not checked yet. The send gate's
-- scheduler ledger digest does not read it.

ALTER TABLE visits ADD COLUMN visit_day_checked INTEGER NOT NULL DEFAULT 0
    CHECK (visit_day_checked IN (0, 1));

-- When Start was last pressed (`started_at` keeps the first). The check asks
-- with it, so a visit started after the check's reads failed still gets one
-- read. NULL, for a visit started before this column, asks for no extra read.
ALTER TABLE visits ADD COLUMN last_started_at TEXT;
