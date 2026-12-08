-- Synthetic rows for rehearsing migration 0012 on a database at 0011 (issue #393).
-- Staging or local only. Every id starts with `rehearsal-12-` so the rows can be
-- found and removed afterwards.
--
-- Seed only while the database is in a recovery hold (see 0008_seed.sql): without
-- it the scheduler would settle the in-flight events and the comparison would
-- report changes that 0012 did not cause.
--
-- 0012 rebuilds visits, visit_recipients and outbound_events and drops the `near`
-- reminder. Shapes covered: visits in every state (drafts with a future expiry),
-- one ended visit per stored end reason, a draft and a running visit beside an
-- ended one with the same appointment, `near` rows (a recipient at their cap of
-- 20) beside rows that stay, a recipient at the cap of 8, one skipped reminder,
-- every outcome, a cancelled message with its cause, and every nullable column
-- both set and NULL.

-- Clear every earlier rehearsal first, children before parents, so this seed
-- never collides with rows another seed left behind. GLOB is case-sensitive,
-- unlike LIKE, so only ids that start with exactly `rehearsal-` match.
DELETE FROM outbound_events
WHERE id GLOB 'rehearsal-*' OR visit_id GLOB 'rehearsal-*' OR recipient_id GLOB 'rehearsal-*';
DELETE FROM visit_recipients WHERE visit_id GLOB 'rehearsal-*' OR recipient_id GLOB 'rehearsal-*';
DELETE FROM visits WHERE id GLOB 'rehearsal-*';
DELETE FROM recipients WHERE id GLOB 'rehearsal-*';

INSERT INTO recipients (id, line_subject, display_name, consented_at, friendship_checked_at, active, created_at) VALUES
    ('rehearsal-12-r-1', 'rehearsal-12-line-1', 'Rehearsal One', '2026-12-08T00:00:00Z', '2026-12-08T00:00:00Z', 1, '2026-12-08T00:00:00Z'),
    ('rehearsal-12-r-2', 'rehearsal-12-line-2', 'Rehearsal Two', '2026-12-08T00:00:00Z', NULL, 1, '2026-12-08T00:00:00Z');

INSERT INTO visits (
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    doctor_code, room_code, patient_number, state, roster_frozen,
    consecutive_unusable_reads, near_last_current_number, latest_observed_at,
    created_at, started_at, draft_expires_at,
    latest_source_read_status, latest_source_read_reason,
    near_prev_observed_number, preflight_last_checked_date
) VALUES
    ('rehearsal-12-v-active', 'ntuh-main', '2027-06-01', 'MED', 'MED-1', 'afternoon',
     'D1', 'R1', 22, 'active', 1, 2, 17, '2027-06-01T06:00:00Z',
     '2026-12-08T00:00:00Z', '2027-06-01T05:00:00Z', NULL,
     'usable', 'none', 16, '2027-05-31'),
    ('rehearsal-12-v-stopping', 'ntuh-main', '2027-06-01', 'OPH', 'OPH-1', 'morning',
     NULL, NULL, 33, 'stopping', 1, 0, NULL, NULL,
     '2026-12-08T00:00:00Z', '2027-06-01T05:00:00Z', NULL,
     'unavailable', 'card_not_found', NULL, NULL),
    ('rehearsal-12-v-draft', 'ntuh-main', '2027-06-02', 'OPH', 'OPH-8', 'morning',
     NULL, NULL, 11, 'draft', 0, 0, NULL, NULL,
     '2026-12-08T00:00:00Z', NULL, '2027-06-04T15:59:00Z',
     'unavailable', 'no_observation', NULL, NULL);

-- One ended visit per end reason. The first shares its appointment with the
-- draft above and the second with the running visit: ended visits never count as
-- duplicates.
INSERT INTO visits (
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    patient_number, state, end_reason, created_at, started_at, ended_at, delete_after
) VALUES
    ('rehearsal-12-v-stopped', 'ntuh-main', '2027-06-02', 'OPH', 'OPH-8', 'morning',
     11, 'ended', 'organizer_stopped', '2026-12-08T00:00:00Z', '2027-06-02T00:00:00Z', '2027-06-02T01:00:00Z', '2027-06-04T01:00:00Z'),
    ('rehearsal-12-v-day-over', 'ntuh-main', '2027-06-01', 'MED', 'MED-1', 'afternoon',
     22, 'ended', 'day_over', '2026-12-08T00:00:00Z', '2027-06-01T00:00:00Z', '2027-06-01T15:59:00Z', '2027-06-03T15:59:00Z'),
    ('rehearsal-12-v-left-list', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-3', 'morning',
     55, 'ended', 'number_left_list', '2026-12-08T00:00:00Z', NULL, '2027-06-03T05:00:00Z', '2027-06-05T05:00:00Z'),
    ('rehearsal-12-v-quiet', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-4', 'morning',
     66, 'ended', 'clinic_quiet', '2026-12-08T00:00:00Z', NULL, '2027-06-03T05:00:00Z', '2027-06-05T05:00:00Z'),
    ('rehearsal-12-v-removed', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-5', 'morning',
     77, 'ended', 'recipients_removed', '2026-12-08T00:00:00Z', NULL, '2027-06-03T05:00:00Z', '2027-06-05T05:00:00Z');

INSERT INTO visit_recipients (visit_id, recipient_id, selected_at) VALUES
    ('rehearsal-12-v-active', 'rehearsal-12-r-1', '2026-12-08T00:01:00Z'),
    ('rehearsal-12-v-active', 'rehearsal-12-r-2', '2026-12-08T00:01:00Z'),
    ('rehearsal-12-v-stopping', 'rehearsal-12-r-1', '2026-12-08T00:01:00Z'),
    ('rehearsal-12-v-draft', 'rehearsal-12-r-1', '2026-12-08T00:01:00Z'),
    ('rehearsal-12-v-stopped', 'rehearsal-12-r-1', '2026-12-08T00:01:00Z'),
    ('rehearsal-12-v-stopped', 'rehearsal-12-r-2', '2026-12-08T00:01:00Z');

-- Twenty near reminders for one visit recipient, which 0012 deletes.
INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count
)
WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 20)
SELECT
    printf('rehearsal-12-e-near-%02d', i), 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'near',
    printf('rehearsal-12-key-near-%02d', i), printf('{"current_number":%d}', i),
    CASE WHEN i < 20 THEN 'superseded' ELSE 'accepted' END,
    printf('2027-06-01T06:%02d:00Z', i), printf('2027-06-01T06:%02d:01Z', i),
    printf('2027-06-01T06:%02d:02Z', i),
    CASE WHEN i < 20 THEN 'superseded_by_newer_near' END,
    printf('2027-06-01T06:%02d:01Z', i), 1
FROM n;

-- The same recipient also sits at the cap of 8, with one skipped reminder.
INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count
) VALUES
    ('rehearsal-12-e-un', 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'unavailable', 'rehearsal-12-key-un', '{"text":"a"}', 'accepted',
     '2027-06-01T07:00:00Z', '2027-06-01T07:00:01Z', '2027-06-01T07:00:02Z', NULL, '2027-06-01T07:00:01Z', 1),
    ('rehearsal-12-e-soon', 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'check_in_soon', 'rehearsal-12-key-soon', '{"text":"a"}', 'pending',
     '2027-06-01T07:01:00Z', NULL, NULL, NULL, NULL, 0),
    ('rehearsal-12-e-passed', 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'passed', 'rehearsal-12-key-passed', '{"text":"a"}', 'in_flight',
     '2027-06-01T07:02:00Z', '2027-06-01T07:02:01Z', NULL, NULL, '2027-06-01T07:02:01Z', 1),
    ('rehearsal-12-e-checked', 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'checked_in', 'rehearsal-12-key-checked', '{"text":"a"}', 'failed',
     '2027-06-01T07:03:00Z', '2027-06-01T07:03:01Z', '2027-06-01T07:03:02Z', 'line_400', '2027-06-01T07:03:01Z', 1),
    ('rehearsal-12-e-close', 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'getting_close', 'rehearsal-12-key-close', '{"text":"a"}', 'unknown',
     '2027-06-01T07:04:00Z', '2027-06-01T07:04:01Z', '2027-06-01T07:04:02Z', 'timeout', '2027-06-01T07:04:01Z', 4),
    ('rehearsal-12-e-almost', 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'almost_turn', 'rehearsal-12-key-almost', '{"text":"a"}', 'superseded',
     '2027-06-01T07:05:00Z', NULL, '2027-06-01T07:05:02Z', NULL, NULL, 0),
    ('rehearsal-12-e-order', 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'check_in_order', 'rehearsal-12-key-order', '{"text":"a"}', 'accepted',
     '2027-06-01T07:06:00Z', '2027-06-01T07:06:01Z', '2027-06-01T07:06:02Z', NULL, '2027-06-01T07:06:01Z', 1),
    ('rehearsal-12-e-left', 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'left_list', 'rehearsal-12-key-left', '{"text":"a"}', 'pending',
     '2027-06-01T07:07:00Z', NULL, NULL, NULL, NULL, 0),
    ('rehearsal-12-e-skipped', 'rehearsal-12-v-active', 'rehearsal-12-r-1', 'left_list_not_checked_in', 'rehearsal-12-key-skip', '{"text":"a"}', 'skipped',
     '2027-06-01T07:07:00Z', NULL, '2027-06-01T07:07:00Z', NULL, NULL, 0);

INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, cancel_cause
) VALUES
    ('rehearsal-12-e-cancelled', 'rehearsal-12-v-stopped', 'rehearsal-12-r-1', 'passed', 'rehearsal-12-key-cancelled', '{"text":"b"}', 'cancelled',
     '2027-06-02T00:30:00Z', 'organizer_stopped'),
    ('rehearsal-12-e-near-stopped', 'rehearsal-12-v-stopped', 'rehearsal-12-r-2', 'near', 'rehearsal-12-key-ns', '{"text":"b"}', 'cancelled',
     '2027-06-02T00:30:00Z', 'organizer_stopped');
