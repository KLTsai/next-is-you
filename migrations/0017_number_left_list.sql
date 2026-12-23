-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it never reads the column); new code does not run on the old schema, because it reads it to decide whether the number left the list
-- Issue #169: the reminder memory of a running visit gains how many reads in a row
-- have listed the clinic's numbers without the patient number, after one that
-- listed it. NULL means no read has listed it yet. No row needs filling in: the
-- promotion rule below means no running visit exists, and a draft has had no read.
--
-- Promote only while production holds no non-draft visit: the send gate's
-- scheduler ledger digest reads this column (docs/CI-CD.md).

ALTER TABLE visits ADD COLUMN listed_absent_reads INTEGER
    CHECK (listed_absent_reads >= 0);
