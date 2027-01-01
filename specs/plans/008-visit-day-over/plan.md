# 規劃：008-visit-day-over

## Source Code (repository root)

```text
src/next_is_you/
├── visit_lifecycle.py   # visit_cutoff、end_day_over_visits、_end
├── scheduler.py         # run_lifecycle、prepare_tick、send_event 的三個檢查點
└── send_gate.py         # 排程檢查的入口，暫停發送中不結束追蹤
tests/
├── test_persistence.py
├── test_scheduler_outbox.py
├── test_send_record_failed_step.py
├── test_visit_lifecycle.py
└── test_visit_lifecycle_callers.py
```
