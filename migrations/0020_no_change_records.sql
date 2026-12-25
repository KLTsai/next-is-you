-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it never reads or writes the table or the column); new code does not run on the old schema, because every visit end and every scheduled read write them
-- Issue #509: the longest time a clinic's page stood still before it moved
-- again, kept to check the 60 minutes after the pilot (#22). A visit carries the
-- value while it runs, and its end copies it into a table of its own, which
-- outlives the visit's 48-hour deletion. A row names no patient number,
-- recipient, doctor or visit. No existing row is read or written, and the send
-- gate's scheduler ledger digest reads neither.

ALTER TABLE visits ADD COLUMN longest_no_change_minutes INTEGER
    CHECK (longest_no_change_minutes >= 0);

CREATE TABLE no_change_records (
    visit_date TEXT NOT NULL,
    department_code TEXT NOT NULL,
    clinic_session TEXT NOT NULL,
    longest_minutes INTEGER NOT NULL CHECK (longest_minutes >= 0),
    end_reason TEXT NOT NULL
);
