-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it never reads or writes the column); new code does not run on the old schema, because every organizer sign-in writes it and the recipient list reads it
-- Issue #488: what the latest sign-in heard from LINE, so the page can tell
-- "not a friend" from "never verified" from "this check failed". The send
-- gate's scheduler ledger digest does not read it. Existing rows stay NULL.

ALTER TABLE recipients ADD COLUMN friendship_last_check TEXT
    CHECK (friendship_last_check IN ('friend', 'not_friend', 'unknown'));
