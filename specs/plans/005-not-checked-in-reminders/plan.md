# 規劃：005-not-checked-in-reminders

## Source Code (repository root)

```text
src/next_is_you/
├── reminder_decision.py         # decide_reminders、_due、_may_have_been_called、_check_in_order_due、own_status_after、reminder_text
├── scheduler.py                 # prepare_tick
├── send_gate.py                 # scheduled_tick
└── domain.py                    # QueueObservation、ReadSkipped、ReadFailed
tests/
├── bdd/backend/features/
│   ├── steps/進度通知/
│   └── support/
├── test_reminder_decision.py
├── test_not_checked_in_flow.py
├── test_may_have_been_called_replay.py
├── test_ntuh_detail_reading.py
├── test_ntuh_afternoon_replay.py
└── test_reminder_kinds.py
```
