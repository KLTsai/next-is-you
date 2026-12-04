-- Risk: rebuild
-- Data at risk: visits, visit_recipients, outbound_events (rebuilt and refilled; cascade from visits)
-- Compatibility: previous code does not run on the new schema (it writes the retired states `stopped` and `expired` and the column `stopped_at`); deploy this migration with the code that reads `ended`
-- Issue #360, ADR 0009: a visit has one end state, `ended`, with an end reason and an ended-at clock.
--
-- visits: `stopped` and `expired` merge into `ended`. Every `stopped` row becomes
-- `ended` with end_reason `organizer_stopped`, every `expired` row becomes `ended`
-- with `day_over`, and `stopped_at` becomes `ended_at` (the 48-hour delete_after
-- is still derived from it and is copied unchanged). A CHECK ties the two
-- together: a visit has an end reason exactly when it is ended. The end_reason
-- CHECK lists all five end reasons so #169, #138 and #244 need no migration.
--
-- outbound_events: outcome `cancelled` and a cancel_cause column. Nothing writes
-- them yet (#361 does). cancel_cause is NULL or one of the five end reasons.
--
-- `superseded` (decided here, once): kept in the outcome CHECK for old rows. It
-- has had no writer since #329, but rows written before it stay readable for
-- their 48 hours of retention, and mapping them would invent a different outcome
-- for a reminder that really was replaced. Nothing new writes it.
--
-- SQLite cannot alter a CHECK, so both tables are rebuilt. Dropping visits would
-- cascade-delete every visit_recipients and outbound_events row (both reference
-- visits with ON DELETE CASCADE), so the two dependent tables are copied aside,
-- dropped, and recreated after visits with their definitions as 0010 left them
-- (every index and trigger), then refilled with every row.
-- Needs a Staging rehearsal before Promote (docs/CI-CD.md).
--
-- Send gate ledger: the scheduler ledger digest covers the visit state and
-- ended_at, which this migration rewrites, so the digest the send gate stored
-- before it no longer matches once any non-draft visit exists. Promote 0011
-- only while no non-draft visit exists. If sending is held with a ledger
-- mismatch anyway, the captain recovers with the existing reconciliation
-- resume (POST /api/organizer/scheduler/resume, docs/CI-CD.md).

CREATE TABLE visit_recipients_keep AS SELECT * FROM visit_recipients;
CREATE TABLE outbound_events_keep AS SELECT * FROM outbound_events;

DROP TABLE outbound_events;
DROP TABLE visit_recipients;

CREATE TABLE visits_v2 (
    id TEXT PRIMARY KEY NOT NULL,
    hospital TEXT NOT NULL,
    visit_date TEXT NOT NULL,
    department_code TEXT NOT NULL,
    clinic_code TEXT NOT NULL,
    clinic_session TEXT NOT NULL CHECK (clinic_session IN ('morning', 'afternoon', 'evening')),
    doctor_code TEXT,
    room_code TEXT,
    patient_number INTEGER NOT NULL CHECK (patient_number > 0),
    state TEXT NOT NULL CHECK (state IN ('draft', 'active', 'stopping', 'ended')),
    roster_frozen INTEGER NOT NULL DEFAULT 0 CHECK (roster_frozen IN (0, 1)),
    consecutive_unusable_reads INTEGER NOT NULL DEFAULT 0 CHECK (consecutive_unusable_reads >= 0),
    near_last_current_number INTEGER,
    latest_observed_at TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    end_reason TEXT CHECK (end_reason IN ('organizer_stopped', 'day_over', 'number_left_list', 'clinic_quiet', 'recipients_removed')),
    ended_at TEXT,
    draft_expires_at TEXT,
    delete_after TEXT,
    latest_source_read_status TEXT NOT NULL DEFAULT 'unavailable'
        CHECK (latest_source_read_status IN ('usable', 'unavailable', 'stale', 'untrusted', 'scope_mismatch', 'invalid')),
    latest_source_read_reason TEXT NOT NULL DEFAULT 'no_observation'
        CHECK (latest_source_read_reason IN ('none', 'no_observation', 'timeout', 'stale_sample', 'untrusted_source', 'scope_mismatch', 'empty_result', 'schema_drift', 'access_denied', 'ambiguous_match', 'invalid_data', 'card_not_found', 'substitute_doctor', 'clinic_not_started')),
    near_prev_observed_number INTEGER,
    preflight_last_checked_date TEXT,
    CHECK ((state = 'ended') = (end_reason IS NOT NULL))
);

INSERT INTO visits_v2 (
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    doctor_code, room_code, patient_number, state, roster_frozen,
    consecutive_unusable_reads, near_last_current_number, latest_observed_at,
    created_at, started_at, end_reason, ended_at, draft_expires_at, delete_after,
    latest_source_read_status, latest_source_read_reason,
    near_prev_observed_number, preflight_last_checked_date
)
SELECT
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    doctor_code, room_code, patient_number,
    CASE WHEN state IN ('stopped', 'expired') THEN 'ended' ELSE state END,
    roster_frozen,
    consecutive_unusable_reads, near_last_current_number, latest_observed_at,
    created_at, started_at,
    CASE state WHEN 'stopped' THEN 'organizer_stopped' WHEN 'expired' THEN 'day_over' END,
    stopped_at, draft_expires_at, delete_after,
    latest_source_read_status, latest_source_read_reason,
    near_prev_observed_number, preflight_last_checked_date
FROM visits;

DROP TABLE visits;
ALTER TABLE visits_v2 RENAME TO visits;

CREATE UNIQUE INDEX one_active_visit_per_appointment
    ON visits (hospital, visit_date, department_code, clinic_code, clinic_session, patient_number)
    WHERE state IN ('active', 'stopping');
CREATE INDEX visits_cleanup_due ON visits (delete_after) WHERE delete_after IS NOT NULL;
CREATE INDEX visits_drafts_due ON visits (draft_expires_at) WHERE state = 'draft';

CREATE TABLE visit_recipients (
    visit_id TEXT NOT NULL REFERENCES visits(id) ON DELETE CASCADE,
    recipient_id TEXT NOT NULL REFERENCES recipients(id) ON DELETE CASCADE,
    selected_at TEXT NOT NULL,
    PRIMARY KEY (visit_id, recipient_id)
);

INSERT INTO visit_recipients (visit_id, recipient_id, selected_at)
SELECT visit_id, recipient_id, selected_at FROM visit_recipients_keep;

CREATE TABLE outbound_events (
    id TEXT PRIMARY KEY NOT NULL,
    visit_id TEXT NOT NULL REFERENCES visits(id) ON DELETE CASCADE,
    recipient_id TEXT NOT NULL REFERENCES recipients(id) ON DELETE CASCADE,
    event_kind TEXT NOT NULL CHECK (event_kind IN (
        'near', 'unavailable', 'check_in_soon', 'passed', 'checked_in',
        'getting_close', 'almost_turn', 'check_in_order', 'left_list',
        'left_list_not_checked_in'
    )),
    retry_key TEXT NOT NULL UNIQUE,
    payload_json TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (
        outcome IN ('pending', 'in_flight', 'accepted', 'failed', 'unknown', 'superseded', 'cancelled')
        OR (outcome = 'skipped' AND event_kind NOT IN ('near', 'unavailable'))
    ),
    created_at TEXT NOT NULL,
    request_started_at TEXT,
    settled_at TEXT,
    error_code TEXT,
    first_request_at TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    cancel_cause TEXT CHECK (cancel_cause IN ('organizer_stopped', 'day_over', 'number_left_list', 'clinic_quiet', 'recipients_removed'))
);

INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count
)
SELECT
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count
FROM outbound_events_keep;

CREATE INDEX outbound_events_pending ON outbound_events (outcome, created_at);

CREATE UNIQUE INDEX one_reminder_per_kind_visit_recipient
    ON outbound_events (visit_id, recipient_id, event_kind)
    WHERE event_kind != 'near';

-- The triggers are created after the refill so restoring rows that already sit
-- at a cap is not blocked.
CREATE TRIGGER outbound_events_near_cap
BEFORE INSERT ON outbound_events
WHEN NEW.event_kind = 'near'
BEGIN
    SELECT CASE WHEN (
        SELECT COUNT(*) FROM outbound_events
        WHERE visit_id = NEW.visit_id AND recipient_id = NEW.recipient_id
            AND event_kind = 'near'
    ) >= 20 THEN RAISE(ABORT, 'near reminder cap of 20 reached for visit recipient') END;
END;

CREATE TRIGGER outbound_events_reminder_cap
BEFORE INSERT ON outbound_events
WHEN NEW.event_kind != 'near' AND NEW.outcome != 'skipped'
BEGIN
    SELECT CASE WHEN (
        SELECT COUNT(*) FROM outbound_events
        WHERE visit_id = NEW.visit_id AND recipient_id = NEW.recipient_id
            AND event_kind != 'near' AND outcome != 'skipped'
    ) >= 8 THEN RAISE(ABORT, 'reminder cap of 8 reached for visit recipient') END;
END;

CREATE TRIGGER outbound_events_skipped_is_final
BEFORE UPDATE OF outcome ON outbound_events
WHEN (OLD.outcome = 'skipped') != (NEW.outcome = 'skipped')
BEGIN
    SELECT RAISE(ABORT, 'a skipped reminder stays skipped');
END;

DROP TABLE outbound_events_keep;
DROP TABLE visit_recipients_keep;
