# 規劃：004-checked-in-reminders

## Source Code (repository root)

```text
src/next_is_you/
├── reminder_decision.py         # decide_reminders、_checked_in_due、_people_ahead、_check_in_order_due、_check_in_order_ahead、_send_most_urgent、reminder_text
├── read_verdict.py              # judged_read、reads_current_number
├── scheduler.py                 # prepare_tick
├── send_gate.py                 # scheduled_tick
└── domain.py                    # QueueObservation、ReadSkipped
tests/
├── bdd/backend/features/
│   ├── steps/進度通知/
│   └── support/
├── test_reminder_decision.py
├── test_reminder_kinds.py
├── test_scheduler_outbox.py
├── test_tick_read_flow.py
├── test_ntuh_detail_reading.py
├── test_ntuh_read_window.py
├── test_ntuh_afternoon_replay.py
├── test_not_checked_in_flow.py
├── test_number_left_list.py
├── test_start_stop_during_interruption.py
├── test_local_acceptance.py
└── test_rehearsal.py
```
