-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it never reads the column); new code needs it to remember the patient's own status between reads
-- Issue #166: the reminder memory of a running visit gains the patient's own
-- status on the latest read that listed numbers (未報到, 初診, 已報到 or 看診中).
-- The message for a number being seen while not checked in is sent only when
-- the previous read showed it not checked in, so the status has to survive from
-- one tick to the next. NULL means no read has listed the patient's number yet,
-- or the latest read that listed numbers did not list it. Stored in a typed
-- column, as #253 decided for reminder memory. The CHECK lists the states of
-- `NumberState` (scripts/check_migrations.py compares the two).
--
-- Promote only while production holds no non-draft visit: the send gate's
-- scheduler ledger digest reads this column (docs/CI-CD.md).

ALTER TABLE visits ADD COLUMN previous_own_status TEXT
    CHECK (previous_own_status IN ('not_checked_in', 'first_visit', 'checked_in', 'in_consultation'));
