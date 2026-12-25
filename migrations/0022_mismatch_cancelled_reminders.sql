-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it still keeps the kind of a requested reminder that a confirmed mismatch cancelled, so it never queues it again); new code runs on the old schema but the old index silently drops the reminder it queues for such a kind, so the corrected clinic gets none until this applies
-- Issue #485: a reminder that the return to draft cancelled for a confirmed
-- mismatch named a clinic the hospital says is wrong, so it no longer holds its
-- kind, requested or not. It still counts toward the cap of 8 when requested, so
-- the cap trigger is unchanged. Only the index changes. No row is read or
-- written. IFNULL: a NULL cause must keep the row in the index.

DROP INDEX one_reminder_per_kind_visit_recipient;

CREATE UNIQUE INDEX one_reminder_per_kind_visit_recipient
    ON outbound_events (visit_id, recipient_id, event_kind)
    WHERE event_kind NOT IN ('first_notice', 'final_notice', 'recovery_notice')
        AND NOT (outcome = 'cancelled' AND (
            attempt_count = 0
            OR IFNULL(cancel_cause, '') IN (
                'clinic_not_scheduled', 'clinic_cancelled', 'doctor_moved'
            )
        ));
