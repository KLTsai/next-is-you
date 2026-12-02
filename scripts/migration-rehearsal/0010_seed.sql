-- Synthetic rows for rehearsing migration 0010 on a database at 0009 (issue #330).
-- Staging or local only. Every id starts with `rehearsal-10-` so the rows can be
-- found and removed afterwards.
--
-- Seed only while the database is in a recovery hold (see 0008_seed.sql): without
-- it the scheduler would settle the in-flight events and the comparison would
-- report changes that 0010 did not cause.
--
-- 0010 rebuilds visits, visit_recipients and outbound_events. Shapes covered:
-- visits in every state with a stored source-read reason each, both kinds that
-- exist before 0009 in every outcome, a visit recipient at the cap of 20 near
-- reminders, the reminder kinds 0009 added (one skipped), and every nullable
-- column both set and NULL.

-- Clear every earlier rehearsal first, children before parents, so this seed
-- never collides with rows another seed left behind. GLOB is case-sensitive,
-- unlike LIKE, so only ids that start with exactly `rehearsal-` match.
DELETE FROM outbound_events
WHERE id GLOB 'rehearsal-*' OR visit_id GLOB 'rehearsal-*' OR recipient_id GLOB 'rehearsal-*';
DELETE FROM visit_recipients WHERE visit_id GLOB 'rehearsal-*' OR recipient_id GLOB 'rehearsal-*';
DELETE FROM visits WHERE id GLOB 'rehearsal-*';
DELETE FROM recipients WHERE id GLOB 'rehearsal-*';

INSERT INTO recipients (id, line_subject, display_name, consented_at, friendship_checked_at, active, created_at) VALUES
    ('rehearsal-10-r-1', 'rehearsal-10-line-1', 'Rehearsal One', '2026-11-22T00:00:00Z', '2026-11-22T00:00:00Z', 1, '2026-11-22T00:00:00Z'),
    ('rehearsal-10-r-2', 'rehearsal-10-line-2', 'Rehearsal Two', '2026-11-22T00:00:00Z', NULL, 1, '2026-11-22T00:00:00Z');

INSERT INTO visits (
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    patient_number, state, created_at, started_at, stopped_at, delete_after
) VALUES
    ('rehearsal-10-v-active', 'ntuh-main', '2027-06-01', 'MED', 'MED-1', 'afternoon',
     22, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', NULL, NULL),
    ('rehearsal-10-v-stopping', 'ntuh-main', '2027-06-01', 'OPH', 'OPH-1', 'morning',
     33, 'stopping', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', NULL, NULL),
    ('rehearsal-10-v-stopped', 'ntuh-main', '2027-06-02', 'OPH', 'OPH-2', 'morning',
     44, 'stopped', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', '2026-11-22T06:00:00Z', '2027-06-04T06:00:00Z');

-- One visit per stored source-read reason that exists before 0010.
INSERT INTO visits (
    id, hospital, visit_date, department_code, clinic_code, clinic_session,
    patient_number, state, created_at, started_at,
    latest_source_read_status, latest_source_read_reason
) VALUES
    ('rehearsal-10-v-card', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-3', 'morning',
     55, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 'unavailable', 'card_not_found'),
    ('rehearsal-10-v-substitute', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-4', 'morning',
     66, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 'unavailable', 'substitute_doctor'),
    ('rehearsal-10-v-empty', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-5', 'morning',
     77, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 'unavailable', 'empty_result'),
    ('rehearsal-10-v-usable', 'ntuh-main', '2027-06-03', 'OPH', 'OPH-6', 'morning',
     88, 'active', '2026-11-22T00:00:00Z', '2026-11-22T05:00:00Z', 'usable', 'none');

INSERT INTO visit_recipients (visit_id, recipient_id, selected_at) VALUES
    ('rehearsal-10-v-active', 'rehearsal-10-r-1', '2026-11-22T00:01:00Z'),
    ('rehearsal-10-v-active', 'rehearsal-10-r-2', '2026-11-22T00:01:00Z'),
    ('rehearsal-10-v-stopping', 'rehearsal-10-r-1', '2026-11-22T00:01:00Z'),
    ('rehearsal-10-v-stopping', 'rehearsal-10-r-2', '2026-11-22T00:01:00Z'),
    ('rehearsal-10-v-stopped', 'rehearsal-10-r-1', '2026-11-22T00:01:00Z'),
    ('rehearsal-10-v-stopped', 'rehearsal-10-r-2', '2026-11-22T00:01:00Z');

-- Twenty near reminders for one visit recipient: the cap the trigger enforces.
INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count
)
WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 20)
SELECT
    printf('rehearsal-10-e-near-%02d', i), 'rehearsal-10-v-active', 'rehearsal-10-r-1', 'near',
    printf('rehearsal-10-key-near-%02d', i), printf('{"current_number":%d}', i),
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
    ('rehearsal-10-e-near-pending', 'rehearsal-10-v-active', 'rehearsal-10-r-2', 'near', 'rehearsal-10-key-np', '{"text":"a"}', 'pending',
     '2027-06-01T06:30:00Z', NULL, NULL, NULL, NULL, 0),
    ('rehearsal-10-e-near-flight', 'rehearsal-10-v-stopping', 'rehearsal-10-r-1', 'near', 'rehearsal-10-key-nf', '{"text":"a"}', 'in_flight',
     '2027-06-01T06:31:00Z', '2027-06-01T06:31:01Z', NULL, NULL, '2027-06-01T06:31:01Z', 1),
    ('rehearsal-10-e-near-failed', 'rehearsal-10-v-stopped', 'rehearsal-10-r-1', 'near', 'rehearsal-10-key-nx', '{"text":"a"}', 'failed',
     '2027-06-01T06:32:00Z', '2027-06-01T06:32:01Z', '2027-06-01T06:32:02Z', 'line_400', '2027-06-01T06:32:01Z', 1),
    ('rehearsal-10-e-near-unknown', 'rehearsal-10-v-stopped', 'rehearsal-10-r-2', 'near', 'rehearsal-10-key-nu', '{"text":"a"}', 'unknown',
     '2027-06-01T06:33:00Z', '2027-06-01T06:33:01Z', '2027-06-01T06:33:02Z', 'timeout', '2027-06-01T06:33:01Z', 4),
    ('rehearsal-10-e-un-pending', 'rehearsal-10-v-active', 'rehearsal-10-r-1', 'unavailable', 'rehearsal-10-key-up', '{"text":"b"}', 'pending',
     '2027-06-01T06:34:00Z', NULL, NULL, NULL, NULL, 0),
    ('rehearsal-10-e-un-accepted', 'rehearsal-10-v-active', 'rehearsal-10-r-2', 'unavailable', 'rehearsal-10-key-ua', '{"text":"b"}', 'accepted',
     '2027-06-01T06:35:00Z', '2027-06-01T06:35:01Z', '2027-06-01T06:35:02Z', NULL, '2027-06-01T06:35:01Z', 1),
    ('rehearsal-10-e-un-flight', 'rehearsal-10-v-stopping', 'rehearsal-10-r-1', 'unavailable', 'rehearsal-10-key-uf', '{"text":"b"}', 'in_flight',
     '2027-06-01T06:36:00Z', '2027-06-01T06:36:01Z', NULL, NULL, '2027-06-01T06:36:01Z', 1),
    ('rehearsal-10-e-un-unknown', 'rehearsal-10-v-stopping', 'rehearsal-10-r-2', 'unavailable', 'rehearsal-10-key-uu', '{"text":"b"}', 'unknown',
     '2027-06-01T06:37:00Z', '2027-06-01T06:37:01Z', '2027-06-01T06:37:02Z', 'timeout', '2027-06-01T06:37:01Z', 2),
    ('rehearsal-10-e-un-failed', 'rehearsal-10-v-stopped', 'rehearsal-10-r-1', 'unavailable', 'rehearsal-10-key-ux', '{"text":"b"}', 'failed',
     '2027-06-01T06:38:00Z', '2027-06-01T06:38:01Z', '2027-06-01T06:38:02Z', 'line_400', '2027-06-01T06:38:01Z', 1),
    ('rehearsal-10-e-un-superseded', 'rehearsal-10-v-stopped', 'rehearsal-10-r-2', 'unavailable', 'rehearsal-10-key-us', '{"text":"b"}', 'superseded',
     '2027-06-01T06:39:00Z', NULL, '2027-06-01T06:39:02Z', NULL, NULL, 0);

-- The reminder kinds 0009 added, one of them skipped.
INSERT INTO visit_recipients (visit_id, recipient_id, selected_at) VALUES
    ('rehearsal-10-v-card', 'rehearsal-10-r-1', '2026-11-22T00:01:00Z');

INSERT INTO outbound_events (
    id, visit_id, recipient_id, event_kind, retry_key, payload_json, outcome,
    created_at, request_started_at, settled_at, error_code, first_request_at,
    attempt_count
) VALUES
    ('rehearsal-10-e-soon', 'rehearsal-10-v-card', 'rehearsal-10-r-1', 'check_in_soon', 'rehearsal-10-key-soon', '{"text":"c"}', 'accepted',
     '2027-06-03T06:00:00Z', '2027-06-03T06:00:01Z', '2027-06-03T06:00:02Z', NULL, '2027-06-03T06:00:01Z', 1),
    ('rehearsal-10-e-close', 'rehearsal-10-v-card', 'rehearsal-10-r-1', 'getting_close', 'rehearsal-10-key-close', '{"text":"c"}', 'pending',
     '2027-06-03T06:10:00Z', NULL, NULL, NULL, NULL, 0),
    ('rehearsal-10-e-skipped', 'rehearsal-10-v-card', 'rehearsal-10-r-1', 'almost_turn', 'rehearsal-10-key-skip', '{"text":"c"}', 'skipped',
     '2027-06-03T06:10:00Z', NULL, '2027-06-03T06:10:00Z', NULL, NULL, 0);
