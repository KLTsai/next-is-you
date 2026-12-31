# 規劃：006-unavailable-message

## Source Code (repository root)

```text
src/next_is_you/
├── reminder_decision.py         # decide_reminders、_owed、_never_seen、_names_number、_send_unavailable、reminder_text
├── read_verdict.py              # judged_read、JudgedRead
├── scheduler.py                 # prepare_tick
├── hospital_registry.py         # is_after_published_start
└── send_gate.py                 # scheduled_tick
tests/
├── bdd/backend/features/
│   ├── steps/進度通知/
│   └── support/
├── test_reminder_decision.py
├── test_tick_read_flow.py
├── test_scheduler_outbox.py
├── test_ntuh_reader.py
├── test_ntuh_detail_reading.py
├── test_ntuh_read_window.py
└── test_visit_day_matching.py
```
