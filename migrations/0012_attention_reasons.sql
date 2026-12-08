-- Risk: rebuild
-- Data at risk: visits, visit_recipients, outbound_events (rebuilt and refilled; `near` reminders are deleted)
-- Compatibility: previous code does not run on the new schema (its ledger digest reads `near_prev_observed_number`); new code does not run on the old schema (ending a visit writes `cancelled_at`)
-- Issue #393: the one attention-reason migration of #144, and the end of the
-- legacy `near` reminder. Needs a Staging rehearsal before Promote
-- (docs/CI-CD.md).
--
-- Promote only while production holds no non-draft visit. The send gate's
-- scheduler ledger digest stops reading `near_prev_observed_number`, so the
-- digest stored before this migration no longer matches once a non-draft visit
-- exists. If sending is held with a ledger mismatch anyway, the captain recovers
-- with the existing reconciliation resume (POST /api/organizer/scheduler/resume,
-- docs/CI-CD.md).
--
-- The new duplicate indexes cover drafts, which no index covered before. The
-- migration fails, and D1 rolls it back, if two draft or running visits already
-- share a hospital, date, session, clinic and patient number; delete the extra
-- draft before applying.
--
-- visit_attention_reasons: the reasons a visit carries, apart from how its last
-- read went (the source-read status). One row per visit and reason; `detail` is
-- what the reason's text names, such as the room and session a doctor moved to.
-- No CHECK on `reason`: the backend list (refusal_catalog) is the constraint.
-- A later rebuild of visits must copy this table aside too (cascade).
--
-- visits: `version` for refusing an edit based on an out-of-date visit (#151). A
-- NULL `clinic_code` is a clinic to be chosen (#150), which only a draft can be.
-- `near_prev_observed_number` is dropped. `near_last_current_number` keeps its
-- name although it holds the highest called (decided in #391).
--
-- Duplicate keys (#151): a draft or running visit is unique by hospital, date,
-- session, clinic and patient number. A unique index never treats two NULL
-- clinic codes as equal, so clinics to be chosen have their own index, by
-- hospital, department, date, session and patient number. Ended visits never
-- count. These replace `one_active_visit_per_appointment`.
--
-- outbound_events:
-- * Kinds: `near` is gone with its cap of 20, and its rows are deleted. Three
--   organizer notice kinds are new: `first_notice`, `final_notice`,
--   `recovery_notice`. They are outside the cap of 8 and outside
--   `one_reminder_per_kind_visit_recipient`, and are never skipped.
-- * `moved_today` is new too: the message a recipient gets when the doctor is
--   found to have moved on the visit day (#154). It is a kind of its own because
--   the recipient may already hold an `unavailable` message. It counts toward the
--   cap of 8, is stored once and is never skipped (captain, 2026-12-08).
-- * `attention_reason`: set on organizer notices and on nothing else. A notice
--   is unique by visit, reason, kind and recipient.
-- * `cancel_cause` also admits the confirmed-mismatch reasons (#148) and
--   `read_no_longer_supports` (#294, ADR 0009).
-- * `cancelled_at`: when a message was cancelled. Rows cancelled before this
--   migration keep it NULL, since the time was never recorded.
--
-- SQLite cannot alter a CHECK, so the tables are rebuilt as 0011 did: the two
-- tables that reference visits are copied aside, dropped, recreated after it and
-- refilled.

CREATE TABLE visit_recipients_keep AS SELECT * FROM visit_recipients;
CREATE TABLE outbound_events_keep AS SELECT * FROM outbound_events;

DROP TABLE outbound_events;
DROP TABLE visit_recipients;

CREATE TABLE visits_v2 (
    id TEXT PRIMARY KEY NOT NULL,
    hospital TEXT NOT NULL,
    visit_date TEXT NOT NULL,
    department_code TEXT NOT NULL,
    clinic_code TEXT,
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
    preflight_last_checked_date TEXT,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    CHECK ((state = 'ended') = (end_reason IS NOT NULL)),
    CHECK (clinic_code IS NOT NULL OR state = 'draft')
);

INSERT INTO visits_v2 (
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    doctor_code, room_code, patient_number, state, roster_frozen,
    consecutive_unusable_reads, near_last_current_number, latest_observed_at,
    created_at, started_at, end_reason, ended_at, draft_expires_at, delete_after,
    latest_source_read_status, latest_source_read_reason,
    preflight_last_checked_date
)
SELECT
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    doctor_code, room_code, patient_number, state, roster_frozen,
    consecutive_unusable_reads, near_last_current_number, latest_observed_at,
    created_at, started_at, end_reason, ended_at, draft_expires_at, delete_after,
    latest_source_read_status, latest_source_read_reason,
    preflight_last_checked_date
FROM visits;

DROP TABLE visits;
ALTER TABLE visits_v2 RENAME TO visits;

CREATE UNIQUE INDEX one_open_visit_per_appointment
    ON visits (hospital, visit_date, clinic_session, clinic_code, patient_number)
    WHERE state IN ('draft', 'active', 'stopping') AND clinic_code IS NOT NULL;
CREATE UNIQUE INDEX one_open_visit_per_clinic_to_be_chosen
    ON visits (hospital, department_code, visit_date, clinic_session, patient_number)
    WHERE state IN ('draft', 'active', 'stopping') AND clinic_code IS NULL;
CREATE INDEX visits_by_state ON visits (state);
CREATE INDEX visits_cleanup_due ON visits (delete_after) WHERE delete_after IS NOT NULL;
CREATE INDEX visits_drafts_due ON visits (draft_expires_at) WHERE state = 'draft';

CREATE TABLE visit_attention_reasons (
    visit_id TEXT NOT NULL REFERENCES visits(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    detail TEXT,
    found_at TEXT NOT NULL,
    PRIMARY KEY (visit_id, reason)
);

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
        'unavailable', 'check_in_soon', 'passed', 'checked_in', 'getting_close',
        'almost_turn', 'check_in_order', 'left_list', 'left_list_not_checked_in',
        'moved_today', 'first_notice', 'final_notice', 'recovery_notice'
    )),
    retry_key TEXT NOT NULL UNIQUE,
    payload_json TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (
        outcome IN ('pending', 'in_flight', 'accepted', 'failed', 'unknown', 'superseded', 'cancelled')
        OR (outcome = 'skipped' AND event_kind NOT IN ('unavailable', 'moved_today', 'first_notice', 'final_notice', 'recovery_notice'))
    ),
    created_at TEXT NOT NULL,
    request_started_at TEXT,
    settled_at TEXT,
    error_code TEXT,
    first_request_at TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    cancel_cause TEXT CHECK (cancel_cause IN (
        'organizer_stopped', 'day_over', 'number_left_list', 'clinic_quiet', 'recipients_removed',
        'clinic_not_scheduled', 'clinic_cancelled', 'doctor_moved',
        'read_no_longer_supports'
    )),
    cancelled_at TEXT,
    attention_reason TEXT,
    CHECK ((event_kind IN ('first_notice', 'final_notice', 'recovery_notice')) = (attention_reason IS NOT NULL))
);

INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count, cancel_cause
)
SELECT
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count, cancel_cause
FROM outbound_events_keep
WHERE event_kind != 'near';

CREATE INDEX outbound_events_pending ON outbound_events (outcome, created_at);
CREATE INDEX outbound_events_by_visit ON outbound_events (visit_id);

CREATE UNIQUE INDEX one_reminder_per_kind_visit_recipient
    ON outbound_events (visit_id, recipient_id, event_kind)
    WHERE event_kind NOT IN ('first_notice', 'final_notice', 'recovery_notice');

CREATE UNIQUE INDEX one_notice_per_reason_kind_visit_recipient
    ON outbound_events (visit_id, attention_reason, event_kind, recipient_id)
    WHERE attention_reason IS NOT NULL;

-- The triggers are created after the refill so restoring rows that already sit
-- at the cap is not blocked.
CREATE TRIGGER outbound_events_reminder_cap
BEFORE INSERT ON outbound_events
WHEN NEW.event_kind NOT IN ('first_notice', 'final_notice', 'recovery_notice')
    AND NEW.outcome != 'skipped'
BEGIN
    SELECT CASE WHEN (
        SELECT COUNT(*) FROM outbound_events
        WHERE visit_id = NEW.visit_id AND recipient_id = NEW.recipient_id
            AND event_kind NOT IN ('first_notice', 'final_notice', 'recovery_notice')
            AND outcome != 'skipped'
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
