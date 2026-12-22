-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it never reads the columns); new code does not run on the old schema, because it reads them to decide the unavailable message
-- Issue #168: the reminder memory of a running visit gains whether any read has
-- named the patient number, so that a number the highest called has passed
-- without it ever appearing can be told apart, and whether any read has shown the
-- clinic calling, which opens the unavailable message before the published start
-- on a read that carries no page. No row needs filling in: the promotion rule
-- below means no running visit exists, and a draft has had no read.
--
-- Promote only while production holds no non-draft visit: the send gate's
-- scheduler ledger digest reads these columns (docs/CI-CD.md).

ALTER TABLE visits ADD COLUMN number_seen INTEGER NOT NULL DEFAULT 0
    CHECK (number_seen IN (0, 1));
ALTER TABLE visits ADD COLUMN clinic_called INTEGER NOT NULL DEFAULT 0
    CHECK (clinic_called IN (0, 1));
