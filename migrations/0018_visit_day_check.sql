-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it never reads the column); new code does not run on the old schema, because it reads the column to check a running visit only once on its day
-- Issue #484: on the visit day a running visit's clinic is checked once against
-- the clinic schedule. `preflight_last_checked_date` cannot carry this: a visit
-- the daily recheck already marked that day is still owed the check. Start clears
-- it. No row needs filling in: 0 means not checked yet. The send gate's
-- scheduler ledger digest does not read it.

ALTER TABLE visits ADD COLUMN visit_day_checked INTEGER NOT NULL DEFAULT 0
    CHECK (visit_day_checked IN (0, 1));
