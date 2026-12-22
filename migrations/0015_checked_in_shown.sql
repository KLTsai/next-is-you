-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it never reads the column); new code does not run on the old schema, because it reads the column to remember that a number was checked in
-- Issue #454: the reminder memory of a running visit gains whether any read has
-- shown the patient's number checked in (已報到) or being seen (看診中). Once
-- true, the check-in-order reminder is never sent, however many later reads
-- leave the number out. `previous_own_status` cannot carry this: the next read
-- that lists numbers overwrites it. No row needs filling in: the promotion rule
-- below means no running visit exists, and a draft has had no read.
--
-- Promote only while production holds no non-draft visit: the send gate's
-- scheduler ledger digest reads this column (docs/CI-CD.md).

ALTER TABLE visits ADD COLUMN checked_in_shown INTEGER NOT NULL DEFAULT 0
    CHECK (checked_in_shown IN (0, 1));
