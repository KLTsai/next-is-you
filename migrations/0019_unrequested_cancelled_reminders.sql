-- Risk: additive
-- Data at risk: none
-- Compatibility: previous code runs on the new schema (it still counts, and keeps the kind of, a cancelled reminder); new code does not run on the old schema: the old index keeps it from queuing a cancelled kind again, and at the cap the old trigger aborts the reminder it queues, which rolls back that tick's whole write
-- Issue #294: a cancelled reminder that was never requested from LINE
-- (`attempt_count` 0) cannot have arrived. It holds no kind and does not count
-- toward the cap of 8; one requested at least once does both, as before. Only
-- the trigger and the index change. No row is read or written.

DROP TRIGGER outbound_events_reminder_cap;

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
            AND NOT (outcome = 'cancelled' AND attempt_count = 0)
    ) >= 8 THEN RAISE(ABORT, 'reminder cap of 8 reached for visit recipient') END;
END;

DROP INDEX one_reminder_per_kind_visit_recipient;

CREATE UNIQUE INDEX one_reminder_per_kind_visit_recipient
    ON outbound_events (visit_id, recipient_id, event_kind)
    WHERE event_kind NOT IN ('first_notice', 'final_notice', 'recovery_notice')
        AND NOT (outcome = 'cancelled' AND attempt_count = 0);
