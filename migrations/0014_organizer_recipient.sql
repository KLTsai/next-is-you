-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it never reads the column or the table); new code needs both to tell an organizer's recipient record from a family member's and to remember an organizer's withdrawal
-- Issue #257: every organizer is also a recipient, so the system can tell them
-- about visit problems on LINE without an invitation. An organizer signing in
-- creates or updates their own recipient record, marked `is_organizer`; the
-- organizer's entry in the recipient list is found by this role, never by a
-- name (an organizer has none, and a family member may be named 設定者).
--
-- Withdrawing erases a recipient row, so an organizer who withdrew as a
-- recipient would be re-added by the next sign-in. `withdrawn_organizers` keeps
-- the LINE ID of an organizer who withdrew (no name, only the withdrawal) so the
-- organizer sign-in can leave them off.

ALTER TABLE recipients ADD COLUMN is_organizer INTEGER NOT NULL DEFAULT 0 CHECK (is_organizer IN (0, 1));

CREATE TABLE withdrawn_organizers (
    line_subject TEXT PRIMARY KEY NOT NULL
);
