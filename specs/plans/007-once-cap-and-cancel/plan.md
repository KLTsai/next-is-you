# 規劃：007-once-cap-and-cancel

## Source Code (repository root)

```text
src/next_is_you/
├── reminder_decision.py         # decide_reminders、_outdone、_send_most_urgent、StoredReminder、StoredReminders、REMINDER_CAP
├── persistence.py               # commit_reminders、owed_events、retryable_events
├── scheduler.py                 # prepare_tick
└── send_gate.py                 # scheduled_tick
migrations/
├── 0019_unrequested_cancelled_reminders.sql   # 資料庫的 8 則上限
└── 0022_mismatch_cancelled_reminders.sql      # 資料庫的同一種只存一則
tests/
├── bdd/backend/features/
│   ├── steps/進度通知/
│   └── support/
├── test_reminder_decision.py
├── test_cancel_unsupported_messages.py
├── test_reminder_kinds.py
├── test_scheduler_outbox.py
└── test_tick_read_flow.py
```
