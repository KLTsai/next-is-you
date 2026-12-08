-- Synthetic rows for rehearsing migration 0011, alone (issue #360) or together
-- with 0012 (issue #411), on a database at 0010.
-- Staging or local only. Every id starts with `rehearsal-11-` so the rows can be
-- found and removed afterwards.
--
-- Seed only while the database is under a send interruption (see 0008_seed.sql): without
-- it the scheduler would settle the in-flight events and the comparison would
-- report changes that the migrations did not cause.
--
-- Both migrations rebuild visits, visit_recipients and outbound_events. Shapes
-- covered: visits in every state (draft, active, stopping, stopped, expired, with
-- stopped_at set and delete_after derived from it), one visit per stored
-- source-read reason, drafts with a future expiry, both kinds that exist before 0009 in every
-- outcome, a visit recipient at the cap of 20 near reminders, the reminder kinds
-- 0009 added (one skipped), and every nullable column both set and NULL.
-- For 0012: a draft beside a stopped visit and a running visit beside an expired
-- one with the same appointment, near_prev_observed_number set, and a visit
-- recipient at the cap of 8 with one skipped reminder beside their near rows.
-- No two draft, active or stopping visits share a hospital, date, session, clinic
-- and patient number, or 0012 would fail.

-- Clear every earlier rehearsal first, children before parents, so this seed
-- never collides with rows another seed left behind. GLOB is case-sensitive,
-- unlike LIKE, so only ids that start with exactly `rehearsal-` match.
DELETE FROM outbound_events
WHERE id GLOB 'rehearsal-*' OR visit_id GLOB 'rehearsal-*' OR recipient_id GLOB 'rehearsal-*';
DELETE FROM visit_recipients WHERE visit_id GLOB 'rehearsal-*' OR recipient_id GLOB 'rehearsal-*';
DELETE FROM visits WHERE id GLOB 'rehearsal-*';
DELETE FROM recipients WHERE id GLOB 'rehearsal-*';

INSERT INTO recipients (id, line_subject, display_name, consented_at, friendship_checked_at, active, created_at) VALUES
    ('rehearsal-11-r-1', 'rehearsal-11-line-1', 'Rehearsal One', '2026-11-22T00:00:00Z', '2026-11-22T00:00:00Z', 1, '2026-11-22T00:00:00Z'),
    ('rehearsal-11-r-2', 'rehearsal-11-line-2', 'Rehearsal Two', '2026-11-22T00:00:00Z', NULL, 1, '2026-11-22T00:00:00Z');

INSERT INTO visits (
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    patient_number, state, created_at, started_at, stopped_at, delete_after,
    draft_expires_at
) VALUES
    ('rehearsal-11-v-active', 'ntuh-main', '2027-06-01', 'MED', 'MED-1', 'afternoon',
     22, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', NULL, NULL, NULL),
    ('rehearsal-11-v-stopping', 'ntuh-main', '2027-06-01', 'OPH', 'OPH-1', 'morning',
     33, 'stopping', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', NULL, NULL, NULL),
    ('rehearsal-11-v-stopped', 'ntuh-main', '2027-06-02', 'OPH', 'OPH-2', 'morning',
     44, 'stopped', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', '2026-11-22T06:00:00Z', '2027-06-04T06:00:00Z', NULL),
    ('rehearsal-11-v-expired', 'ntuh-main', '2027-06-02', 'OPH', 'OPH-7', 'morning',
     99, 'expired', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', '2027-06-02T15:59:00Z', '2027-06-04T15:59:00Z', NULL),
    ('rehearsal-11-v-draft', 'ntuh-main', '2027-06-02', 'OPH', 'OPH-8', 'morning',
     11, 'draft', '2026-11-22T00:00:00Z', NULL, NULL, NULL, '2027-06-04T15:59:00Z'),
    -- Same appointment as the stopped and the expired visit above.
    ('rehearsal-11-v-draft-beside', 'ntuh-main', '2027-06-02', 'OPH', 'OPH-2', 'morning',
     44, 'draft', '2026-11-22T00:00:00Z', NULL, NULL, NULL, '2027-06-04T15:59:00Z'),
    ('rehearsal-11-v-active-beside', 'ntuh-main', '2027-06-02', 'OPH', 'OPH-7', 'morning',
     99, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', NULL, NULL, NULL);

-- Every nullable visit column that a running visit can hold, set.
INSERT INTO visits (
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    doctor_code, room_code, patient_number, state, roster_frozen,
    consecutive_unusable_reads, near_last_current_number, latest_observed_at,
    created_at, started_at, near_prev_observed_number, preflight_last_checked_date
) VALUES
    ('rehearsal-11-v-full', 'ntuh-main', '2027-06-04', 'MED', 'MED-2', 'morning',
     'D1', 'R1', 23, 'active', 1, 2, 17, '2027-06-04T01:00:00Z',
     '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 16, '2027-06-03');

-- One visit per stored source-read reason from 0008 on.
INSERT INTO visits (
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    patient_number, state, created_at, started_at,
    latest_source_read_status, latest_source_read_reason
) VALUES
    ('rehearsal-11-v-card', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-3', 'morning',
     55, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 'unavailable', 'card_not_found'),
    ('rehearsal-11-v-substitute', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-4', 'morning',
     66, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 'unavailable', 'substitute_doctor'),
    ('rehearsal-11-v-empty', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-5', 'morning',
     77, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 'unavailable', 'empty_result'),
    ('rehearsal-11-v-usable', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-6', 'morning',
     88, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 'usable', 'none'),
    ('rehearsal-11-v-not-started', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-9', 'morning',
     12, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 'unavailable', 'clinic_not_started');

INSERT INTO visit_recipients (visit_id, recipient_id, selected_at) VALUES
    ('rehearsal-11-v-active', 'rehearsal-11-r-1', '2026-11-22T00:01:00Z'),
    ('rehearsal-11-v-active', 'rehearsal-11-r-2', '2026-11-22T00:01:00Z'),
    ('rehearsal-11-v-stopping', 'rehearsal-11-r-1', '2026-11-22T00:01:00Z'),
    ('rehearsal-11-v-stopping', 'rehearsal-11-r-2', '2026-11-22T00:01:00Z'),
    ('rehearsal-11-v-stopped', 'rehearsal-11-r-1', '2026-11-22T00:01:00Z'),
    ('rehearsal-11-v-stopped', 'rehearsal-11-r-2', '2026-11-22T00:01:00Z'),
    ('rehearsal-11-v-expired', 'rehearsal-11-r-1', '2026-11-22T00:01:00Z');

-- Twenty near reminders for one visit recipient: the cap the trigger enforces.
INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count
)
WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 20)
SELECT
    printf('rehearsal-11-e-near-%02d', i), 'rehearsal-11-v-active', 'rehearsal-11-r-1', 'near',
    printf('rehearsal-11-key-near-%02d', i), printf('{"current_number":%d}', i),
    CASE WHEN i < 20 THEN 'superseded' ELSE 'accepted' END,
    printf('2027-06-01T06:%02d:00Z', i), printf('2027-06-01T06:%02d:01Z', i),
    printf('2027-06-01T06:%02d:02Z', i),
    CASE WHEN i < 20 THEN 'superseded_by_newer_near' END,
    printf('2027-06-01T06:%02d:01Z', i), 1
FROM n;

INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count
) VALUES
    ('rehearsal-11-e-near-pending', 'rehearsal-11-v-active', 'rehearsal-11-r-2', 'near', 'rehearsal-11-key-np', '{"text":"a"}', 'pending',
     '2027-06-01T06:30:00Z', NULL, NULL, NULL, NULL, 0),
    ('rehearsal-11-e-near-flight', 'rehearsal-11-v-stopping', 'rehearsal-11-r-1', 'near', 'rehearsal-11-key-nf', '{"text":"a"}', 'in_flight',
     '2027-06-01T06:31:00Z', '2027-06-01T06:31:01Z', NULL, NULL, '2027-06-01T06:31:01Z', 1),
    ('rehearsal-11-e-near-failed', 'rehearsal-11-v-stopped', 'rehearsal-11-r-1', 'near', 'rehearsal-11-key-nx', '{"text":"a"}', 'failed',
     '2027-06-01T06:32:00Z', '2027-06-01T06:32:01Z', '2027-06-01T06:32:02Z', 'line_400', '2027-06-01T06:32:01Z', 1),
    ('rehearsal-11-e-near-unknown', 'rehearsal-11-v-stopped', 'rehearsal-11-r-2', 'near', 'rehearsal-11-key-nu', '{"text":"a"}', 'unknown',
     '2027-06-01T06:33:00Z', '2027-06-01T06:33:01Z', '2027-06-01T06:33:02Z', 'timeout', '2027-06-01T06:33:01Z', 4),
    ('rehearsal-11-e-un-pending', 'rehearsal-11-v-active', 'rehearsal-11-r-1', 'unavailable', 'rehearsal-11-key-up', '{"text":"b"}', 'pending',
     '2027-06-01T06:34:00Z', NULL, NULL, NULL, NULL, 0),
    ('rehearsal-11-e-un-accepted', 'rehearsal-11-v-active', 'rehearsal-11-r-2', 'unavailable', 'rehearsal-11-key-ua', '{"text":"b"}', 'accepted',
     '2027-06-01T06:35:00Z', '2027-06-01T06:35:01Z', '2027-06-01T06:35:02Z', NULL, '2027-06-01T06:35:01Z', 1),
    ('rehearsal-11-e-un-flight', 'rehearsal-11-v-stopping', 'rehearsal-11-r-1', 'unavailable', 'rehearsal-11-key-uf', '{"text":"b"}', 'in_flight',
     '2027-06-01T06:36:00Z', '2027-06-01T06:36:01Z', NULL, NULL, '2027-06-01T06:36:01Z', 1),
    ('rehearsal-11-e-un-unknown', 'rehearsal-11-v-stopping', 'rehearsal-11-r-2', 'unavailable', 'rehearsal-11-key-uu', '{"text":"b"}', 'unknown',
     '2027-06-01T06:37:00Z', '2027-06-01T06:37:01Z', '2027-06-01T06:37:02Z', 'timeout', '2027-06-01T06:37:01Z', 2),
    ('rehearsal-11-e-un-failed', 'rehearsal-11-v-stopped', 'rehearsal-11-r-1', 'unavailable', 'rehearsal-11-key-ux', '{"text":"b"}', 'failed',
     '2027-06-01T06:38:00Z', '2027-06-01T06:38:01Z', '2027-06-01T06:38:02Z', 'line_400', '2027-06-01T06:38:01Z', 1),
    ('rehearsal-11-e-un-superseded', 'rehearsal-11-v-stopped', 'rehearsal-11-r-2', 'unavailable', 'rehearsal-11-key-us', '{"text":"b"}', 'superseded',
     '2027-06-01T06:39:00Z', NULL, '2027-06-01T06:39:02Z', NULL, NULL, 0);

-- The reminder kinds 0009 added, one of them skipped.
INSERT INTO visit_recipients (visit_id, recipient_id, selected_at) VALUES
    ('rehearsal-11-v-card', 'rehearsal-11-r-1', '2026-11-22T00:01:00Z');

INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count
) VALUES
    ('rehearsal-11-e-soon', 'rehearsal-11-v-card', 'rehearsal-11-r-1', 'check_in_soon', 'rehearsal-11-key-soon', '{"text":"c"}', 'accepted',
     '2027-06-03T06:00:00Z', '2027-06-03T06:00:01Z', '2027-06-03T06:00:02Z', NULL, '2027-06-03T06:00:01Z', 1),
    ('rehearsal-11-e-close', 'rehearsal-11-v-card', 'rehearsal-11-r-1', 'getting_close', 'rehearsal-11-key-close', '{"text":"c"}', 'pending',
     '2027-06-03T06:10:00Z', NULL, NULL, NULL, NULL, 0),
    ('rehearsal-11-e-skipped', 'rehearsal-11-v-card', 'rehearsal-11-r-1', 'almost_turn', 'rehearsal-11-key-skip', '{"text":"c"}', 'skipped',
     '2027-06-03T06:10:00Z', NULL, '2027-06-03T06:10:00Z', NULL, NULL, 0);

-- With e-un-pending above, these put one visit recipient at the cap of 8
-- reminders other than near, plus one skipped, beside their 20 near rows.
INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at
)
WITH k(kind, outcome) AS (VALUES
    ('check_in_soon', 'pending'), ('passed', 'pending'), ('checked_in', 'pending'),
    ('getting_close', 'pending'), ('almost_turn', 'pending'),
    ('check_in_order', 'pending'), ('left_list', 'pending'),
    ('left_list_not_checked_in', 'skipped'))
SELECT
    'rehearsal-11-e-cap-' || kind, 'rehearsal-11-v-active', 'rehearsal-11-r-1', kind,
    'rehearsal-11-key-cap-' || kind, '{"text":"d"}', outcome, '2027-06-01T07:00:00Z'
FROM k;
